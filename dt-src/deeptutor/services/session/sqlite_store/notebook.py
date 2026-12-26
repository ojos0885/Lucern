"""Notebook entry upserts, staged cards, assessments, and reading quiz state."""

from __future__ import annotations

from collections.abc import Sequence
import sqlite3
import time
from typing import Any

from deeptutor.core.assessment import (
    ASSESSMENT_RESULTS,
    ASSESSMENT_TYPES,
    QUESTION_ORIGIN_TYPES,
    normalize_assessment_source,
)

from .common import (
    _json_dumps,
    _json_loads,
)


class SQLiteNotebookMixin:
    """Manage notebook upserts, staged card decisions, assessments, and reading quiz rewards."""

    # ── Notebook entries ──────────────────────────────────────────────

    @staticmethod
    def _optional_float(value: Any) -> float | None:
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @classmethod
    def _notebook_assessment_values(
        cls, item: dict[str, Any], is_correct: int | None
    ) -> tuple[Any, ...]:
        assessment_type = str(item.get("assessment_type") or "").strip()
        if assessment_type not in ASSESSMENT_TYPES:
            assessment_type = ""
        result = str(item.get("result") or "").strip()
        if is_correct is None:
            # An unassessed answer must not become a wrong answer merely
            # because None is falsey, including in mastery projections.
            result = "ungraded"
        elif result not in ASSESSMENT_RESULTS:
            result = "correct" if is_correct else "incorrect"
        try:
            raw_attempts = item.get("attempt_count")
            attempt_count = max(1, int(raw_attempts if raw_attempts is not None else 1))
        except (TypeError, ValueError):
            attempt_count = 1
        try:
            raw_hints = item.get("hints_used")
            hints_used = max(0, int(raw_hints if raw_hints is not None else 0))
        except (TypeError, ValueError):
            hints_used = 0
        return (
            assessment_type,
            result,
            str(item.get("mastery_path_id") or ""),
            str(item.get("knowledge_point_id") or ""),
            attempt_count,
            hints_used,
            cls._optional_float(item.get("confidence")),
            cls._optional_float(item.get("response_time")),
            cls._optional_float(item.get("quality")),
        )

    @staticmethod
    def _notebook_origin(
        session_id: str | None,
        item: dict[str, Any],
    ) -> tuple[str | None, str, str]:
        """Return the optional navigation session and durable entry identity."""
        navigation_session = str(session_id or item.get("session_id") or "").strip() or None
        origin_type = str(item.get("origin_type") or "conversation").strip()
        if origin_type not in QUESTION_ORIGIN_TYPES:
            raise ValueError(f"Unsupported question origin: {origin_type}")
        origin_ref = str(item.get("origin_ref") or "").strip()
        if origin_type == "conversation":
            if navigation_session is None:
                raise ValueError("Conversation question origins require session_id")
            if origin_ref and origin_ref != navigation_session:
                raise ValueError("Conversation origin_ref must match session_id")
            origin_ref = navigation_session
        elif not origin_ref:
            raise ValueError(f"{origin_type} question origins require origin_ref")
        return navigation_session, origin_type, origin_ref

    def _upsert_notebook_entries_in_conn(
        self,
        conn: sqlite3.Connection,
        session_id: str | None,
        items: list[dict[str, Any]],
    ) -> int:
        if not items:
            return 0
        now = time.time()
        upserted = 0
        for item in items:
            navigation_session, origin_type, origin_ref = self._notebook_origin(session_id, item)
            if navigation_session is not None and (
                conn.execute(
                    "SELECT id FROM sessions WHERE id = ?", (navigation_session,)
                ).fetchone()
                is None
            ):
                raise ValueError(f"Session not found: {navigation_session}")
            question = (item.get("question") or "").strip()
            question_id = (item.get("question_id") or "").strip()
            if not question or not question_id:
                continue
            turn_id = (item.get("turn_id") or "").strip()
            # ``user_answer_images`` is an optional list of records
            # ``[{id, url, filename, mime_type}, …]``. We serialise it
            # here so callers that only know about text don't need to
            # know JSON. ``None`` keeps the existing column value on
            # UPDATE (avoid clobbering stored images on a partial
            # upsert that only changes ``is_correct``).
            images_value = item.get("user_answer_images")
            images_json = _json_dumps(images_value) if isinstance(images_value, list) else None
            source = normalize_assessment_source(
                item.get("source"),
                origin_type=origin_type,
                material_id=item.get("material_id"),
            )
            raw_correct = item.get("is_correct", False)
            is_correct = None if raw_correct is None else 1 if raw_correct else 0
            existing = conn.execute(
                """
                SELECT is_correct, source, material_id, material_title, section_id,
                       section_title, mastery_path_id, knowledge_point_id
                FROM notebook_entries
                WHERE origin_type = ? AND origin_ref = ?
                  AND turn_id = ? AND question_id = ?
                """,
                (origin_type, origin_ref, turn_id, question_id),
            ).fetchone()
            previous = (
                bool(existing["is_correct"])
                if existing is not None and existing["is_correct"] is not None
                else None
            )
            if existing is not None and existing["material_id"]:
                incoming_material = str(item.get("material_id") or "")
                incoming_section = str(item.get("section_id") or "")
                if incoming_material and incoming_material != existing["material_id"]:
                    raise ValueError("Conflicting material for an existing question")
                if (
                    incoming_section
                    and existing["section_id"]
                    and incoming_section != existing["section_id"]
                ):
                    raise ValueError("Conflicting page for an existing question")
                # The aggregate quiz-results write may omit provenance. Keep
                # the verified per-question source rather than blanking it.
                item = {
                    **item,
                    "material_id": incoming_material or existing["material_id"],
                    "material_title": item.get("material_title") or existing["material_title"],
                    "section_id": incoming_section or existing["section_id"],
                    "section_title": item.get("section_title") or existing["section_title"],
                }
                if not incoming_material:
                    source = normalize_assessment_source(
                        existing["source"],
                        origin_type=origin_type,
                        material_id=item.get("material_id"),
                    )
            if is_correct is None:
                score_trend = "new" if existing is None else "unchanged"
            elif previous is None or previous == bool(is_correct):
                score_trend = "new" if previous is None else "unchanged"
            else:
                score_trend = "improved" if is_correct else "declined"
            provenance = (
                source,
                str(item.get("material_id") or ""),
                str(item.get("material_title") or ""),
                str(item.get("section_id") or ""),
                str(item.get("section_title") or ""),
                score_trend,
            )
            # Round 68 P0.1 (Q1+Q2): Unified KC Write Gate on every notebook_entries upsert
            # Preserves explicit structured ASCII IDs & mastery_path_id links; resolves free-text
            # and empty tags through kc_aliases -> exact Mastery KP -> kc_registry -> rule taxonomy.
            raw_kp = str(item.get("knowledge_point_id") or "").strip()
            raw_mp = str(item.get("mastery_path_id") or "").strip()
            if existing is not None and not raw_kp and not raw_mp and existing["knowledge_point_id"]:
                # Aggregate result saves may omit the KC and source path.
                raw_kp = existing["knowledge_point_id"]
                raw_mp = existing["mastery_path_id"]
                item = {**item, "knowledge_point_id": raw_kp, "mastery_path_id": raw_mp}
            try:
                from deeptutor.services.practice.learner_model import assign_canonical_kc_in_conn

                canonical_kc, _ = assign_canonical_kc_in_conn(
                    conn,
                    raw_tag=raw_kp,
                    question=question,
                    explanation=str(item.get("explanation") or ""),
                    section_title=str(item.get("section_title") or ""),
                    material_title=str(item.get("material_title") or ""),
                    mastery_path_id=raw_mp,
                )
                if canonical_kc and canonical_kc != raw_kp:
                    item = {**item, "knowledge_point_id": canonical_kc}
            except Exception:  # noqa: BLE001
                pass
            assessment = self._notebook_assessment_values(item, is_correct)
            resolved_on_insert = (
                0
                if assessment[1] == "ungraded"
                else 1
                if assessment[1] == "voided" or is_correct
                else 0
            )
            suppress_fsrs = 1 if bool(item.get("suppress_fsrs") or item.get("_paper_fsrs_suppressed")) else 0
            try:
                from deeptutor.services.practice.taxonomy import resolve_entry_taxonomy_in_conn

                tax_gb, tax_subj, tax_mod, tax_src, tax_ts = resolve_entry_taxonomy_in_conn(
                    conn,
                    {
                        **item,
                        "knowledge_point_id": str(item.get("knowledge_point_id") or ""),
                        "mastery_path_id": str(item.get("mastery_path_id") or ""),
                        "material_id": str(item.get("material_id") or ""),
                        "material_title": str(item.get("material_title") or ""),
                        "section_id": str(item.get("section_id") or ""),
                        "section_title": str(item.get("section_title") or ""),
                        "suppress_fsrs": suppress_fsrs,
                        "question": question,
                    },
                    now=now,
                )
            except Exception:  # noqa: BLE001
                tax_gb, tax_subj, tax_mod, tax_src, tax_ts = ("", "", "", "", 0.0)
            conn.execute(
                """
                INSERT INTO notebook_entries (
                    session_id, origin_type, origin_ref, turn_id, question_id,
                    question, question_type, options_json, correct_answer,
                    explanation, difficulty, user_answer,
                    user_answer_images_json, source, material_id,
                    material_title, section_id, section_title, score_trend,
                    assessment_type, result, mastery_path_id, knowledge_point_id,
                    attempt_count, hints_used, confidence, response_time, quality,
                    is_correct, resolved, bookmarked, followup_session_id,
                    suppress_fsrs, grade_band, subject_id, module_id,
                    taxonomy_source, taxonomy_updated_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, '', ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(origin_type, origin_ref, turn_id, question_id) DO UPDATE SET
                    session_id = excluded.session_id,
                    question = excluded.question,
                    question_type = excluded.question_type,
                    options_json = excluded.options_json,
                    correct_answer = excluded.correct_answer,
                    explanation = excluded.explanation,
                    difficulty = excluded.difficulty,
                    user_answer = excluded.user_answer,
                    user_answer_images_json = CASE
                        WHEN ? THEN notebook_entries.user_answer_images_json
                        ELSE excluded.user_answer_images_json
                    END,
                    source = excluded.source,
                    material_id = excluded.material_id,
                    material_title = excluded.material_title,
                    section_id = excluded.section_id,
                    section_title = excluded.section_title,
                    score_trend = excluded.score_trend,
                    assessment_type = excluded.assessment_type,
                    result = excluded.result,
                    mastery_path_id = excluded.mastery_path_id,
                    knowledge_point_id = CASE
                        WHEN notebook_entries.taxonomy_source = 'manual' THEN notebook_entries.knowledge_point_id
                        ELSE excluded.knowledge_point_id
                    END,
                    attempt_count = excluded.attempt_count,
                    hints_used = excluded.hints_used,
                    confidence = excluded.confidence,
                    response_time = excluded.response_time,
                    quality = excluded.quality,
                    is_correct = excluded.is_correct,
                    suppress_fsrs = excluded.suppress_fsrs,
                    grade_band = CASE
                        WHEN notebook_entries.taxonomy_source = 'manual' THEN notebook_entries.grade_band
                        ELSE excluded.grade_band
                    END,
                    subject_id = CASE
                        WHEN notebook_entries.taxonomy_source = 'manual' THEN notebook_entries.subject_id
                        ELSE excluded.subject_id
                    END,
                    module_id = CASE
                        WHEN notebook_entries.taxonomy_source = 'manual' THEN notebook_entries.module_id
                        ELSE excluded.module_id
                    END,
                    taxonomy_source = CASE
                        WHEN notebook_entries.taxonomy_source = 'manual' THEN notebook_entries.taxonomy_source
                        ELSE excluded.taxonomy_source
                    END,
                    taxonomy_updated_at = CASE
                        WHEN notebook_entries.taxonomy_source = 'manual' THEN notebook_entries.taxonomy_updated_at
                        ELSE excluded.taxonomy_updated_at
                    END,
                    resolved = CASE
                        WHEN excluded.result = 'ungraded' THEN notebook_entries.resolved
                        WHEN excluded.result = 'voided' THEN 1
                        WHEN excluded.is_correct = 1 THEN 1
                        WHEN excluded.is_correct = 0 AND notebook_entries.is_correct = 1 THEN 0
                        ELSE notebook_entries.resolved
                    END,
                    updated_at = excluded.updated_at
                """,
                (
                    navigation_session,
                    origin_type,
                    origin_ref,
                    turn_id,
                    question_id,
                    question,
                    item.get("question_type") or "",
                    _json_dumps(item.get("options") or {}),
                    item.get("correct_answer") or "",
                    item.get("explanation") or "",
                    item.get("difficulty") or "",
                    item.get("user_answer") or "",
                    images_json if images_json is not None else "[]",
                    *provenance,
                    *assessment,
                    is_correct,
                    resolved_on_insert,
                    suppress_fsrs,
                    tax_gb,
                    tax_subj,
                    tax_mod,
                    tax_src,
                    tax_ts,
                    now,
                    now,
                    images_json is None,
                ),
            )
            upserted += 1
        return upserted

    def _upsert_notebook_entries_sync(
        self,
        session_id: str | None,
        items: list[dict[str, Any]],
    ) -> int:
        with self._connect() as conn:
            return self._upsert_notebook_entries_in_conn(conn, session_id, items)

    async def upsert_notebook_entries(
        self,
        session_id: str | None,
        items: list[dict[str, Any]],
    ) -> int:
        return await self._run(self._upsert_notebook_entries_sync, session_id, items)

    def _decide_staged_card_sync(
        self, draft_id: str, action: str, edited_question: str | None, edited_answer: str | None,
    ) -> dict[str, Any]:
        from deeptutor.services.practice.closed_loop_engine import ensure_closed_loop_tables
        from deeptutor.services.practice.learner_model import resolve_canonical_kc_id
        from deeptutor.services.practice.material_scope import assert_staged_access

        with self._connect() as conn:
            ensure_closed_loop_tables(conn)
            # Canonical KC lookup can write through a separate connection. Do
            # that before acquiring the SQLite writer lock for the decision.
            conn.commit()
            query = "SELECT * FROM practice_staged_cards WHERE draft_id = ?"
            assert_staged_access(conn, [draft_id])
            preview = conn.execute(query, (draft_id,)).fetchone()
            if preview is None:
                raise KeyError("Staged card not found")
            kc_id = ""
            if preview["status"] == "pending" and action == "accept":
                kc_id, _ = resolve_canonical_kc_id(
                    self.db_path,
                    raw_tag=preview["knowledge_point_id"],
                    question=preview["question"] or "",
                    explanation=preview["explanation"] or "",
                    material_title=preview["material_title"],
                )

            conn.execute("BEGIN IMMEDIATE")
            assert_staged_access(conn, [draft_id])
            card = conn.execute(query, (draft_id,)).fetchone()
            if card is None:
                raise KeyError("Staged card not found")
            if card["status"] != "pending":
                return {"draft_id": draft_id, "status": card["status"], "committed_entry_id": card["committed_entry_id"]}

            now = time.time()
            if action == "discard":
                conn.execute(
                    "UPDATE practice_staged_cards SET status='discarded', decided_at=? WHERE draft_id=?",
                    (now, draft_id),
                )
                return {"draft_id": draft_id, "status": "discarded", "committed_entry_id": None}

            question = (card["question"] if edited_question is None else edited_question).strip()
            answer = (card["correct_answer"] if edited_answer is None else edited_answer).strip()
            if not question or not answer:
                raise ValueError("A review card needs a question and an answer")
            session_id = card["session_id"] or "staged_inbox_session"
            session = conn.execute("SELECT deleted_at FROM sessions WHERE id=?", (session_id,)).fetchone()
            if session is not None and session["deleted_at"] is not None:
                raise KeyError("The source conversation has been deleted")
            if session is None:
                conn.execute(
                    "INSERT INTO sessions(id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                    (session_id, (card["material_title"] or "对话自动提炼卡片")[:100], now, now),
                )
            # Keep the existing identity so a partially saved draft left by an
            # older build is recovered in place instead of making a duplicate.
            question_id = f"stg_{draft_id[-12:]}"
            occ_options: dict[str, Any] = {}
            occ_raw = str(card["occlusion_json"] or "").strip() if "occlusion_json" in card.keys() else ""
            if occ_raw:
                import json as _json

                try:
                    occ_parsed = _json.loads(occ_raw)
                    if isinstance(occ_parsed, dict):
                        occ_options = {"__lucern_image_occlusion__": occ_parsed}
                except ValueError:
                    occ_options = {}
            source_kind = str(card["source_kind"] or "chat").strip() if "source_kind" in card.keys() else "chat"
            self._upsert_notebook_entries_in_conn(conn, session_id, [{
                "question_id": question_id,
                "question": question,
                "question_type": card["question_type"] or "fill_in_blank",
                "options": occ_options,
                "correct_answer": answer,
                "explanation": card["explanation"],
                "is_correct": None,
                "source": source_kind or "chat",
                "material_id": card["material_id"],
                "material_title": card["material_title"],
                "knowledge_point_id": kc_id or card["knowledge_point_id"],
                "section_title": f"p.{card['locator']}" if card["locator"] > 0 else "",
            }])
            entry = conn.execute(
                "SELECT id FROM notebook_entries WHERE origin_type='conversation' AND origin_ref=? AND turn_id='' AND question_id=?",
                (session_id, question_id),
            ).fetchone()
            if entry is None:
                raise RuntimeError("The accepted card could not be saved")

            entry_id = int(entry["id"])
            conn.execute(
                """INSERT INTO practice_review_state(entry_id, is_mistake, first_wrong_at, due_at)
                   VALUES (?, 0, ?, ?)
                   ON CONFLICT(entry_id) DO UPDATE SET is_mistake=0, due_at=excluded.due_at
                   WHERE practice_review_state.review_count=0""",
                (entry_id, now, now - 1),
            )
            conn.execute(
                """UPDATE practice_staged_cards
                   SET status='accepted', committed_entry_id=?, question=?, correct_answer=?, decided_at=?
                   WHERE draft_id=?""",
                (entry_id, question, answer, now, draft_id),
            )
            return {"draft_id": draft_id, "status": "accepted", "committed_entry_id": entry_id}

    async def decide_staged_card(
        self, draft_id: str, action: str, *, edited_question: str | None = None, edited_answer: str | None = None,
    ) -> dict[str, Any]:
        return await self._run(self._decide_staged_card_sync, draft_id, action, edited_question, edited_answer)

    def _append_assessment_attempt_sync(
        self,
        session_id: str | None,
        notebook_entry_id: int | None,
        attempt: dict[str, Any],
    ) -> bool:
        attempt_id = str(attempt.get("attempt_id") or "").strip()
        question_id = str(attempt.get("question_id") or "").strip()
        if not attempt_id or not question_id:
            raise ValueError("attempt_id and question_id are required")
        navigation_session, origin_type, origin_ref = self._notebook_origin(session_id, attempt)
        with self._connect() as conn:
            if navigation_session is not None and (
                conn.execute(
                    "SELECT id FROM sessions WHERE id = ?", (navigation_session,)
                ).fetchone()
                is None
            ):
                raise ValueError(f"Session not found: {navigation_session}")
            conn.execute(
                """
                INSERT OR IGNORE INTO assessment_attempts (
                    attempt_id, notebook_entry_id, session_id, origin_type,
                    origin_ref, turn_id, question_id, source, assessment_type, result,
                    mastery_path_id, knowledge_point_id, occurred_at,
                    assessment_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    attempt_id,
                    notebook_entry_id,
                    navigation_session,
                    origin_type,
                    origin_ref,
                    str(attempt.get("turn_id") or ""),
                    question_id,
                    normalize_assessment_source(
                        attempt.get("source"),
                        origin_type=origin_type,
                        material_id=attempt.get("material_id"),
                    ),
                    str(attempt.get("assessment_type") or "quiz"),
                    str(attempt.get("result") or "ungraded"),
                    str(attempt.get("mastery_path_id") or ""),
                    str(attempt.get("knowledge_point_id") or ""),
                    float(attempt.get("occurred_at") or time.time()),
                    _json_dumps(attempt),
                ),
            )
            inserted = bool(conn.execute("SELECT changes()").fetchone()[0])
            conn.commit()
        return inserted

    async def append_assessment_attempt(
        self,
        session_id: str | None,
        notebook_entry_id: int | None,
        attempt: dict[str, Any],
    ) -> bool:
        """Append one immutable assessment event; duplicate ids are idempotent."""
        return await self._run(
            self._append_assessment_attempt_sync,
            session_id,
            notebook_entry_id,
            attempt,
        )

    def _record_assessment_sync(
        self,
        session_id: str | None,
        item: dict[str, Any],
        attempt: dict[str, Any],
    ) -> tuple[int, bool, bool]:
        """Commit the evidence event and its latest-card projection together.

        The event is inserted first inside the transaction. A retry with the
        same submission id leaves the latest card alone, even if a newer
        attempt has since changed it.
        """
        attempt_id = str(attempt.get("attempt_id") or "").strip()
        question_id = str(attempt.get("question_id") or "").strip()
        if not attempt_id or not question_id:
            raise ValueError("attempt_id and question_id are required")
        navigation_session, origin_type, origin_ref = self._notebook_origin(session_id, attempt)
        turn_id = str(attempt.get("turn_id") or "").strip()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT assessment_json, notebook_entry_id FROM assessment_attempts "
                "WHERE attempt_id = ?",
                (attempt_id,),
            ).fetchone()
            if existing is not None:
                original = _json_loads(str(existing["assessment_json"]), {})
                identity_fields = (
                    "origin_type",
                    "origin_ref",
                    "turn_id",
                    "question_id",
                    "source",
                    "assessment_type",
                    "user_answer",
                    "result",
                    "mastery_path_id",
                    "knowledge_point_id",
                )
                if any(original.get(key) != attempt.get(key) for key in identity_fields):
                    raise ValueError(f"Conflicting assessment submission id: {attempt_id}")
                entry_id = existing["notebook_entry_id"]
                if entry_id is None:
                    row = conn.execute(
                        "SELECT id FROM notebook_entries WHERE origin_type = ? "
                        "AND origin_ref = ? AND turn_id = ? AND question_id = ?",
                        (origin_type, origin_ref, turn_id, question_id),
                    ).fetchone()
                    entry_id = row["id"] if row is not None else None
                return int(entry_id) if entry_id is not None else 0, False, False

            if (
                navigation_session is not None
                and conn.execute(
                    "SELECT id FROM sessions WHERE id = ?", (navigation_session,)
                ).fetchone()
                is None
            ):
                raise ValueError(f"Session not found: {navigation_session}")
            if str(attempt.get("source") or "") == "immersive_reading":
                row = conn.execute(
                    "SELECT COUNT(*) AS count FROM assessment_attempts "
                    "WHERE origin_type = ? AND origin_ref = ? AND turn_id = ? AND question_id = ?",
                    (origin_type, origin_ref, turn_id, question_id),
                ).fetchone()
                count = int(row["count"]) + 1
                item = {**item, "attempt_count": count}
                attempt = {**attempt, "attempt_count": count}
            latest = conn.execute(
                "SELECT occurred_at FROM assessment_attempts "
                "WHERE origin_type = ? AND origin_ref = ? AND turn_id = ? AND question_id = ? "
                "ORDER BY occurred_at DESC LIMIT 1",
                (origin_type, origin_ref, turn_id, question_id),
            ).fetchone()
            occurred_at = float(attempt.get("occurred_at") or time.time())
            # BEGIN IMMEDIATE serializes new attempts. Within one clock tick the
            # new row follows existing rows (the same tie-break as the history
            # view). Replays have already returned above. IDs are not clocks.
            is_latest = latest is None or occurred_at >= float(latest["occurred_at"])
            conn.execute(
                """
                INSERT INTO assessment_attempts (
                    attempt_id, notebook_entry_id, session_id, origin_type,
                    origin_ref, turn_id, question_id, source, assessment_type, result,
                    mastery_path_id, knowledge_point_id, occurred_at,
                    assessment_json
                ) VALUES (?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    attempt_id,
                    navigation_session,
                    origin_type,
                    origin_ref,
                    turn_id,
                    question_id,
                    normalize_assessment_source(
                        attempt.get("source"),
                        origin_type=origin_type,
                        material_id=attempt.get("material_id"),
                    ),
                    str(attempt.get("assessment_type") or "quiz"),
                    str(attempt.get("result") or "ungraded"),
                    str(attempt.get("mastery_path_id") or ""),
                    str(attempt.get("knowledge_point_id") or ""),
                    occurred_at,
                    _json_dumps(attempt),
                ),
            )
            upserted = (
                self._upsert_notebook_entries_in_conn(conn, session_id, [item]) if is_latest else 0
            )
            row = conn.execute(
                "SELECT id, knowledge_point_id FROM notebook_entries WHERE origin_type = ? "
                "AND origin_ref = ? AND turn_id = ? AND question_id = ?",
                (origin_type, origin_ref, turn_id, question_id),
            ).fetchone()
            if row is None:
                raise ValueError("Assessment projection was not persisted")
            entry_id = int(row["id"])
            resolved_kp = str(row["knowledge_point_id"] or "").strip()
            if resolved_kp and not str(attempt.get("knowledge_point_id") or "").strip():
                conn.execute(
                    "UPDATE assessment_attempts SET notebook_entry_id = ?, knowledge_point_id = ? WHERE attempt_id = ?",
                    (entry_id, resolved_kp, attempt_id),
                )
            else:
                conn.execute(
                    "UPDATE assessment_attempts SET notebook_entry_id = ? WHERE attempt_id = ?",
                    (entry_id, attempt_id),
                )
        return entry_id, bool(upserted), True

    async def record_assessment(
        self,
        session_id: str | None,
        item: dict[str, Any],
        attempt: dict[str, Any],
    ) -> tuple[int, bool, bool]:
        """Atomically append one assessment and refresh its Question Bank card."""
        return await self._run(self._record_assessment_sync, session_id, item, attempt)

    def _get_assessment_attempt_sync(self, attempt_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT assessment_json FROM assessment_attempts WHERE attempt_id = ?",
                (attempt_id,),
            ).fetchone()
        if row is None:
            return None
        value = _json_loads(str(row["assessment_json"]), {})
        return value if isinstance(value, dict) else None

    async def get_assessment_attempt(self, attempt_id: str) -> dict[str, Any] | None:
        return await self._run(self._get_assessment_attempt_sync, attempt_id)

    def _mark_assessment_link_applied_sync(self, attempt_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE assessment_attempts SET linked_applied = 1 WHERE attempt_id = ?",
                (attempt_id,),
            )

    async def mark_assessment_link_applied(self, attempt_id: str) -> None:
        await self._run(self._mark_assessment_link_applied_sync, attempt_id)

    def _pending_linked_assessments_sync(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT assessment_json FROM assessment_attempts WHERE linked_applied = 0 "
                "AND mastery_path_id != '' AND knowledge_point_id != '' "
                "AND source != 'mastery_path' AND result NOT IN ('ungraded', 'voided') "
                "ORDER BY occurred_at, rowid"
            ).fetchall()
        return [
            value
            for row in rows
            if isinstance(value := _json_loads(str(row["assessment_json"]), {}), dict)
        ]

    async def pending_linked_assessments(self) -> list[dict[str, Any]]:
        return await self._run(self._pending_linked_assessments_sync)

    def _list_assessment_attempts_sync(
        self,
        session_id: str,
        question_id: str,
    ) -> list[dict[str, Any]]:
        clauses = ["session_id = ?"]
        params: list[Any] = [session_id]
        if question_id:
            clauses.append("question_id = ?")
            params.append(question_id)
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT assessment_json FROM assessment_attempts "
                f"WHERE {' AND '.join(clauses)} ORDER BY occurred_at, rowid",  # nosec B608
                tuple(params),
            ).fetchall()
        return [_json_loads(str(row["assessment_json"]), {}) for row in rows]

    async def list_assessment_attempts(
        self,
        session_id: str,
        *,
        question_id: str = "",
    ) -> list[dict[str, Any]]:
        """Return immutable attempts in replay order for one session."""
        return await self._run(
            self._list_assessment_attempts_sync,
            session_id,
            question_id,
        )

    def _put_reading_quiz_pending_sync(
        self, material_id: str, locator: int, questions: list[Any]
    ) -> int:
        material = str(material_id or "").strip()
        if not material:
            return 0
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM reading_quiz_pending WHERE material_id = ? AND locator = ?",
                (material, int(locator)),
            )
            stored = 0
            for index, question in enumerate(questions or [], start=1):
                if not isinstance(question, dict):
                    continue
                question_id = str(question.get("id") or f"q_{index}").strip()
                if not question_id:
                    continue
                conn.execute(
                    """
                    INSERT INTO reading_quiz_pending (
                        material_id, locator, question_id, question_json, created_at
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (material, int(locator), question_id, _json_dumps(question), now),
                )
                stored += 1
            conn.commit()
        return stored

    async def put_reading_quiz_pending(
        self, material_id: str, locator: int, questions: list[Any]
    ) -> int:
        """Replace the server-side answer keys for one reading quiz."""
        return await self._run(
            self._put_reading_quiz_pending_sync, material_id, locator, list(questions or [])
        )

    def _get_reading_quiz_pending_sync(
        self,
        material_id: str,
        locator: int,
        question_ids: Sequence[str] | None = None,
    ) -> dict[str, dict[str, Any]]:
        material = str(material_id or "").strip()
        sql = """
            SELECT question_id, question_json FROM reading_quiz_pending
            WHERE material_id = ? AND locator = ?
        """
        params: list[Any] = [material, int(locator)]
        if question_ids is not None:
            wanted = [str(qid).strip() for qid in question_ids if str(qid).strip()]
            if not wanted:
                return {}
            placeholders = ",".join("?" for _ in wanted)
            sql += f" AND question_id IN ({placeholders})"  # nosec B608
            params.extend(wanted)
        with self._connect() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
        pending: dict[str, dict[str, Any]] = {}
        for row in rows:
            parsed = _json_loads(row["question_json"], {})
            if isinstance(parsed, dict):
                pending[str(row["question_id"])] = parsed
        return pending

    async def get_reading_quiz_pending(
        self,
        material_id: str,
        locator: int,
        question_ids: Sequence[str] | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Return stored reading-quiz items keyed by question id (includes answer keys)."""
        return await self._run(
            self._get_reading_quiz_pending_sync,
            material_id,
            locator,
            None if question_ids is None else tuple(question_ids),
        )

    def _best_reading_quiz_results_sync(
        self, material_id: str, locator: int, question_ids: Sequence[str]
    ) -> dict[str, dict[str, bool]]:
        material = str(material_id or "").strip()
        section = str(int(locator))
        wanted = list(dict.fromkeys(str(qid).strip() for qid in question_ids if str(qid).strip()))
        if not material or not wanted:
            return {}
        placeholders = ",".join("?" for _ in wanted)
        with self._connect() as conn:
            query = f"""
                SELECT question_id, assessment_json FROM assessment_attempts
                WHERE source = 'immersive_reading'
                  AND question_id IN ({placeholders})
                """  # nosec B608 - fixed SQL columns with bound values
            rows = conn.execute(
                query,
                tuple(wanted),
            ).fetchall()
        results: dict[str, dict[str, bool]] = {}
        for row in rows:
            value = _json_loads(str(row["assessment_json"]), {})
            if not isinstance(value, dict):
                continue
            if str(value.get("material_id") or "") != material:
                continue
            if str(value.get("section_id") or "") != section:
                continue
            question_id = str(row["question_id"])
            correct = str(value.get("result") or "") == "correct"
            current = results.setdefault(question_id, {"attempted": True, "correct": False})
            current["correct"] = current["correct"] or correct
        return results

    async def best_reading_quiz_results(
        self, material_id: str, locator: int, question_ids: Sequence[str]
    ) -> dict[str, dict[str, bool]]:
        """Return the best immutable result for each current quiz question."""
        return await self._run(
            self._best_reading_quiz_results_sync,
            material_id,
            locator,
            tuple(question_ids),
        )

    def _upsert_reading_quiz_reward_sync(
        self, material_id: str, locator: int, stars: int
    ) -> dict[str, Any]:
        material = str(material_id or "").strip()
        normalized_locator = int(locator)
        normalized_stars = max(1, int(stars))
        if not material:
            raise ValueError("material_id is required")
        now = time.time()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT stars FROM reading_quiz_rewards WHERE material_id = ? AND locator = ?",
                (material, normalized_locator),
            ).fetchone()
            previous = int(row["stars"]) if row is not None else 0
            awarded = normalized_stars > previous
            conn.execute(
                """
                INSERT INTO reading_quiz_rewards (
                    material_id, locator, stars, updated_at
                ) VALUES (?, ?, ?, ?)
                ON CONFLICT(material_id, locator) DO UPDATE SET
                    stars = excluded.stars,
                    updated_at = excluded.updated_at
                WHERE excluded.stars > reading_quiz_rewards.stars
                """,
                (material, normalized_locator, normalized_stars, now),
            )
            conn.commit()
        return {
            "locator": normalized_locator,
            "stars": max(normalized_stars, previous),
            "updated_at": now,
            "awarded": awarded,
        }

    async def upsert_reading_quiz_reward(
        self, material_id: str, locator: int, stars: int
    ) -> dict[str, Any]:
        """Raise, never lower, a chapter's server-owned star watermark."""
        return await self._run(self._upsert_reading_quiz_reward_sync, material_id, locator, stars)

    def _list_reading_quiz_rewards_sync(self, material_id: str) -> list[dict[str, Any]]:
        material = str(material_id or "").strip()
        if not material:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT locator, stars, updated_at FROM reading_quiz_rewards "
                "WHERE material_id = ? ORDER BY locator",
                (material,),
            ).fetchall()
        return [
            {
                "locator": int(row["locator"]),
                "stars": int(row["stars"]),
                "updated_at": float(row["updated_at"]),
            }
            for row in rows
        ]

    async def list_reading_quiz_rewards(self, material_id: str) -> list[dict[str, Any]]:
        return await self._run(self._list_reading_quiz_rewards_sync, material_id)

    def _reading_quiz_reward_totals_sync(self, material_ids: Sequence[str]) -> dict[str, int]:
        wanted = list(
            dict.fromkeys(
                str(material_id).strip() for material_id in material_ids if str(material_id).strip()
            )
        )
        if not wanted:
            return {}
        placeholders = ",".join("?" for _ in wanted)
        with self._connect() as conn:
            query = f"""
                SELECT material_id, SUM(stars) AS stars
                FROM reading_quiz_rewards
                WHERE material_id IN ({placeholders})
                GROUP BY material_id
                """  # nosec B608 - fixed SQL columns with bound values
            rows = conn.execute(
                query,
                tuple(wanted),
            ).fetchall()
        return {str(row["material_id"]): int(row["stars"]) for row in rows}

    async def reading_quiz_reward_totals(self, material_ids: Sequence[str]) -> dict[str, int]:
        """Return total reward stars for a library page in one query."""
        return await self._run(self._reading_quiz_reward_totals_sync, tuple(material_ids))
