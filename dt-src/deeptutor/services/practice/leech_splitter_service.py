"""Review a model-proposed card split before staging its children together."""

from __future__ import annotations

import base64
import hmac
import json
from pathlib import Path
import secrets
import sqlite3
import time

from deeptutor.services.storage.sqlite_conn import open_sqlite

from .card_inbox import _card_fingerprint, _find_active_card, _record_source
from .card_quality import audit_card_candidate
from .closed_loop_engine.llm_helpers import PracticeModelError, _call_llm_json
from .closed_loop_engine.pedagogy import ensure_closed_loop_tables
from .isomorphic_variant_service import (
    contains_printed_expression,
    solve_expression,
    source_entry,
    source_version,
)
from .math_verifier import check_symbolic_equivalence


def _signature(payload: bytes) -> bytes:
    from deeptutor.multi_user.identity import load_or_create_auth_secret

    key = hmac.digest(load_or_create_auth_secret().encode(), b"lucern-practice-split-v1", "sha256")
    return hmac.digest(key, payload, "sha256")


def _validated_cards(raw, material_id: str) -> list[dict]:
    if not isinstance(raw, list) or not 2 <= len(raw) <= 3:
        raise ValueError("A split must contain two or three atomic cards")
    cards = []
    fingerprints = set()
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("Invalid split card")
        question = str(item.get("question") or "").strip()
        answer = str(item.get("answer") or "").strip()
        if not question or not answer or len(question) > 1600 or len(answer) > 400:
            raise ValueError("Each card needs a concise prompt and answer")
        audit = audit_card_candidate(question=question, correct_answer=answer)
        if not audit["passed"]:
            raise ValueError(", ".join(audit["issues"]))
        expression = str(item.get("expression") or "").strip()
        mathematical = any(ch.isdigit() for ch in answer) and any(
            op in question for op in ("+", "-", "−", "*", "^", "/", "×", "÷", "=")
        )
        if mathematical and not expression:
            raise ValueError("Supply the printed expression for independent math verification")
        if expression:
            if not contains_printed_expression(question, expression):
                raise ValueError("Printed and verified expressions differ")
            solved = solve_expression(
                expression,
                str(item.get("operation") or "evaluate"),
                str(item.get("variable") or "x"),
            )
            if check_symbolic_equivalence(answer, solved)[0] is not True:
                raise ValueError("Mathematical answer did not verify")
        fingerprint = _card_fingerprint(question, answer, material_id, "leech_split")
        if fingerprint in fingerprints:
            raise ValueError("Two proposed cards are duplicates")
        fingerprints.add(fingerprint)
        cards.append(
            {
                "question": question,
                "answer": answer,
                "fingerprint": fingerprint,
                "score": audit["score"],
            }
        )
    return cards


async def preview_leech_split(
    db: Path, entry_id: int, *, allowed: set[str] | None, language: str
) -> dict:
    with open_sqlite(f"{db.resolve().as_uri()}?mode=ro", uri=True) as conn:
        original = source_entry(conn, entry_id, allowed)
    prompt = (
        "Split the original into two or three independently answerable atomic study cards, preserving "
        "its facts. Return JSON {cards:[{question,answer}]}. For each arithmetic or algebra card include "
        "expression (exact calculation displayed in that card), operation (solve/evaluate/expand/derivative), "
        "and variable. Use solve with the complete linear equation and a numerical answer for a question "
        "asking for the unknown. For an intermediate numerical step, show the standalone calculation "
        "in the question and use evaluate with that calculation as expression. Use plain text math. "
        "Use the requested language. Do not invent material."
    )
    source = {
        "question": original["question"],
        "answer": original["correct_answer"],
        "explanation": original.get("explanation"),
        "language": language,
    }
    for attempt in range(2):
        try:
            response = await _call_llm_json(
                prompt,
                json.dumps(source, ensure_ascii=False),
                language=language,
                timeout_sec=45,
                max_output_tokens=1500,
                report_failures=True,
            )
            if not response:
                return {"status": "model_required"}
            cards = _validated_cards(response.get("cards"), str(original.get("material_id") or ""))
            break
        except PracticeModelError as exc:
            if exc.status != "invalid_model_output" or attempt == 1:
                return {"status": exc.status}
            source["verification_feedback"] = (
                "Return a complete JSON object containing the cards array."
            )
        except (ValueError, TypeError, ArithmeticError) as exc:
            if attempt == 1:
                return {"status": "verification_failed", "reason": str(exc)}
            source["verification_feedback"] = str(exc)
    with open_sqlite(f"{db.resolve().as_uri()}?mode=ro", uri=True) as conn:
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name='practice_staged_cards'"
        ).fetchone():
            for c in cards:
                if conn.execute(
                    "SELECT 1 FROM practice_staged_cards WHERE fingerprint=? AND status!='discarded'",
                    (c["fingerprint"],),
                ).fetchone():
                    raise ValueError("A proposed card already exists")
    claims = {
        "db": str(db.resolve()),
        "entry": entry_id,
        "source": source_version(original),
        "expires": time.time() + 3600,
        "cards": cards,
        "nonce": secrets.token_hex(10),
    }
    raw = json.dumps(claims, ensure_ascii=False, separators=(",", ":")).encode()
    token = base64.urlsafe_b64encode(_signature(raw) + raw).decode()
    return {
        "status": "preview",
        "entry_id": entry_id,
        "preview_token": token,
        "cards": [{"question": c["question"], "answer": c["answer"]} for c in cards],
    }


def commit_leech_split(
    db: Path,
    entry_id: int,
    *,
    preview_token: str,
    confirmed: bool,
    suspend_original: bool,
    allowed: set[str] | None,
) -> dict:
    if confirmed is not True:
        raise ValueError("Confirm the preview first")
    try:
        raw = base64.urlsafe_b64decode(preview_token)
        if len(raw) < 33 or not hmac.compare_digest(raw[:32], _signature(raw[32:])):
            raise ValueError
        claims = json.loads(raw[32:])
    except (ValueError, TypeError):
        raise ValueError("Preview expired or invalid; request a new preview") from None
    if (
        claims["db"] != str(db.resolve())
        or claims["entry"] != entry_id
        or claims["expires"] < time.time()
    ):
        raise ValueError("Preview no longer applies")
    now = time.time()
    with open_sqlite(db) as conn:
        source_entry(conn, entry_id, allowed)
        ensure_closed_loop_tables(conn)
        conn.execute("BEGIN IMMEDIATE")
        original = source_entry(conn, entry_id, allowed)
        if source_version(original) != claims["source"]:
            raise ValueError("The original card changed; preview it again")
        conn.execute("""CREATE TABLE IF NOT EXISTS practice_split_receipts (
            preview_id TEXT PRIMARY KEY, entry_id INTEGER NOT NULL, result_json TEXT NOT NULL)""")
        receipt = conn.execute(
            "SELECT result_json FROM practice_split_receipts WHERE preview_id=?", (claims["nonce"],)
        ).fetchone()
        if receipt:
            return json.loads(receipt[0])
        children = []
        conn.row_factory = sqlite3.Row
        material_id = original.get("material_id") or ""
        for c in claims["cards"]:
            fp = _card_fingerprint(c["question"], c["answer"], material_id, "leech_split")
            if _find_active_card(conn, fp, material_id, "fill_in_blank") is not None:
                raise ValueError("A proposed card already exists")
            draft_id = "inbox_" + secrets.token_hex(7)
            conn.execute(
                """INSERT INTO practice_staged_cards(
                draft_id, session_id, turn_id, material_id, material_title, locator,
                knowledge_point_id, question, question_type, correct_answer, explanation, source_excerpt,
                status, created_at, source_kind, quality_score, quality_issues_json, fingerprint
                ) VALUES (?, ?, '', ?, ?, ?, ?, ?, 'fill_in_blank', ?, '', '', 'pending', ?, 'leech_split', ?, '[]', ?)""",
                (
                    draft_id,
                    original.get("session_id") or "card_inbox_session",
                    original.get("material_id") or "",
                    original.get("material_title") or "",
                    int(original.get("locator") or 0),
                    original.get("knowledge_point_id") or "",
                    c["question"],
                    c["answer"],
                    now,
                    c["score"],
                    fp,
                ),
            )
            _record_source(conn, draft_id, {
                "source_kind": "leech_split", "session_id": original.get("session_id"),
                "material_id": material_id, "material_title": original.get("material_title"),
                "locator": original.get("locator"), "created_at": now,
            })
            children.append({"draft_id": draft_id, "question": c["question"]})
        if suspend_original:
            conn.execute(
                """INSERT INTO practice_review_state(
                entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease, streak, lapses, review_count, version, suspended)
                VALUES (?,0,?,?,1,2.5,0,0,0,1,1) ON CONFLICT(entry_id) DO UPDATE SET suspended=1,version=version+1""",
                (entry_id, now, now + 86400),
            )
        result = {
            "status": "committed",
            "parent_entry_id": entry_id,
            "parent_suspended": suspend_original,
            "staged_children": children,
        }
        conn.execute(
            "INSERT INTO practice_split_receipts VALUES (?,?,?)",
            (claims["nonce"], entry_id, json.dumps(result)),
        )
        return result
