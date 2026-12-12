"""Question bank filtering, listing, statistics, and entry CRUD."""

from __future__ import annotations

from collections.abc import Sequence
import json
import sqlite3
import time
from typing import Any

from deeptutor.core.assessment import (
    ASSESSMENT_RESULTS,
    normalize_assessment_source,
    normalize_origin_type,
)
from deeptutor.multi_user.learning_access import (
    assigned_reading_material_ids,
    notebook_entry_acl_sql,
)

from .common import (
    _GRADED_RESULT_SQL,
    _GRADED_RESULT_SQL_UNALIASED,
    _NOT_RECYCLED_ENTRY_SQL,
    SCORE_TRENDS,
    QuestionBankQuery,
    _escape_like,
    _json_loads,
)
from .notebook import SQLiteNotebookMixin


def _bank_scope(requested=None, alias=""):
    assigned = assigned_reading_material_ids()
    if assigned is not None:
        requested = assigned if requested is None else assigned.intersection(requested)
    clause, bindings = notebook_entry_acl_sql(requested, alias=alias, leading_and=False)
    return clause or "1", bindings


class SQLiteQuestionBankMixin:
    """Query, filter, aggregate, update, and delete question bank entries."""

    @staticmethod
    def _serialize_notebook_entry(row: sqlite3.Row) -> dict[str, Any]:
        keys = set(row.keys())
        images: list[dict[str, Any]] = []
        if "user_answer_images_json" in keys:
            raw_images = _json_loads(row["user_answer_images_json"], [])
            if isinstance(raw_images, list):
                images = [r for r in raw_images if isinstance(r, dict)]
        is_correct = None if row["is_correct"] is None else bool(row["is_correct"])
        stored_result = (row["result"] or "") if "result" in keys else ""
        if is_correct is None:
            result = "ungraded"
        elif stored_result in ASSESSMENT_RESULTS:
            result = stored_result
        else:
            result = "correct" if is_correct else "incorrect"
        assessment_type = (row["assessment_type"] or "") if "assessment_type" in keys else ""
        session_id = (row["session_id"] or "") if "session_id" in keys else ""
        raw_origin_type = (row["origin_type"] or "") if "origin_type" in keys else ""
        origin_ref = (
            (row["origin_ref"] or session_id)
            if "origin_ref" in keys
            else session_id
        )
        material_id = (row["material_id"] or "") if "material_id" in keys else ""
        if not material_id and str(raw_origin_type).strip().lower() in {
            "reading",
            "material",
            "immersive_reading",
        }:
            material_id = str(origin_ref or "").strip()
        origin_type = normalize_origin_type(
            raw_origin_type,
            session_id=session_id,
            material_id=material_id,
        )
        raw_source = (row["source"] or "") if "source" in keys else ""
        source = normalize_assessment_source(
            raw_source,
            origin_type=origin_type,
            material_id=material_id,
        )
        raw_trend = ((row["score_trend"] or "") if "score_trend" in keys else "").strip()
        score_trend = raw_trend if raw_trend in SCORE_TRENDS else "new"
        return {
            "id": int(row["id"]),
            "session_id": session_id,
            "session_title": row["session_title"] or "" if "session_title" in keys else "",
            "origin_type": origin_type,
            "origin_ref": origin_ref,
            "turn_id": (row["turn_id"] or "") if "turn_id" in keys else "",
            "question_id": row["question_id"] or "",
            "question": row["question"],
            "question_type": row["question_type"] or "",
            "options": _json_loads(row["options_json"], {}),
            "correct_answer": row["correct_answer"] or "",
            "explanation": row["explanation"] or "",
            "difficulty": row["difficulty"] or "",
            "user_answer": row["user_answer"] or "",
            "user_answer_images": images,
            "is_correct": is_correct,
            "source": source,
            "material_id": material_id,
            "material_title": (row["material_title"] or "") if "material_title" in keys else "",
            "section_id": (row["section_id"] or "") if "section_id" in keys else "",
            "section_title": (row["section_title"] or "") if "section_title" in keys else "",
            "score_trend": score_trend,
            "assessment_type": assessment_type,
            "result": result,
            "mastery_path_id": (row["mastery_path_id"] or "") if "mastery_path_id" in keys else "",
            "knowledge_point_id": (row["knowledge_point_id"] or "")
            if "knowledge_point_id" in keys
            else "",
            "grade_band": (row["grade_band"] or "") if "grade_band" in keys else "",
            "subject_id": (row["subject_id"] or "") if "subject_id" in keys else "",
            "module_id": (row["module_id"] or "") if "module_id" in keys else "",
            "taxonomy_source": (row["taxonomy_source"] or "") if "taxonomy_source" in keys else "",
            "attempt_count": int(row["attempt_count"]) if "attempt_count" in keys else 1,
            "hints_used": int(row["hints_used"]) if "hints_used" in keys else 0,
            "confidence": SQLiteNotebookMixin._optional_float(
                row["confidence"] if "confidence" in keys else None
            ),
            "response_time": SQLiteNotebookMixin._optional_float(
                row["response_time"] if "response_time" in keys else None
            ),
            "quality": SQLiteNotebookMixin._optional_float(
                row["quality"] if "quality" in keys else None
            ),
            "resolved": bool(row["resolved"]) if "resolved" in keys else is_correct is True,
            "bookmarked": bool(row["bookmarked"]),
            "followup_session_id": row["followup_session_id"] or "",
            "ai_judgment": (row["ai_judgment"] or "") if "ai_judgment" in keys else "",
            "created_at": float(row["created_at"]),
            "updated_at": float(row["updated_at"]),
        }

    # ---- question bank (notebook_entries) queries -----------------------

    @staticmethod
    def _question_bank_filters(
        query: QuestionBankQuery,
        kc_ids=(),
        *,
        conn: sqlite3.Connection | None = None,
    ) -> tuple[str, str, list[Any]]:
        """Build the ``(join, where, params)`` triple shared by list + count.

        Kept apart from the SELECT so the row query and the COUNT query can
        never drift into filtering different sets — the bug that makes a
        paginated list report a total it does not contain.
        """
        joins: list[str] = []
        conditions: list[str] = []
        params: list[Any] = []

        scope, scope_params = _bank_scope(query.allowed_material_ids, alias="n")
        conditions.extend((scope, _NOT_RECYCLED_ENTRY_SQL.format(entries="n")))
        params.extend(scope_params)
        if not query.material_id and query.source != "paper":
            from deeptutor.services.practice.learner_model import (
                PAPER_DIGEST_QUESTION_PREFIXES,
                paper_digest_entry_sql,
            )

            if conn is not None:
                conditions.append(f"NOT ({paper_digest_entry_sql(conn, alias='n')})")
            else:
                digest_clauses = [
                    "lower(COALESCE(n.knowledge_point_id, '')) LIKE 'paper:%'",
                    *(f"n.question LIKE '{prefix}%'" for prefix in PAPER_DIGEST_QUESTION_PREFIXES),
                ]
                conditions.append("NOT (" + " OR ".join(digest_clauses) + ")")
        if query.mistakes_only:
            conditions.append(
                "EXISTS (SELECT 1 FROM practice_review_state r WHERE r.entry_id = n.id AND r.is_mistake = 1)"
            )
        if query.category_id is not None:
            joins.append(" INNER JOIN notebook_entry_categories ec ON ec.entry_id = n.id")
            conditions.append("ec.category_id = ?")
            params.append(query.category_id)
        elif query.uncategorized:
            conditions.append(
                "NOT EXISTS (SELECT 1 FROM notebook_entry_categories ec WHERE ec.entry_id = n.id)"
            )
        if query.bookmarked is not None:
            conditions.append("n.bookmarked = ?")
            params.append(1 if query.bookmarked else 0)
        if query.is_correct is not None:
            conditions.append("n.is_correct = ?")
            params.append(1 if query.is_correct else 0)
            if not query.is_correct:
                conditions.append(_GRADED_RESULT_SQL)
        if query.assessment_type:
            conditions.append("n.assessment_type = ?")
            params.append(query.assessment_type)
        if query.result:
            if query.result in {"correct", "incorrect"}:
                conditions.append(
                    "(n.result = ? OR (COALESCE(n.result, '') = '' AND n.is_correct = ?))"
                )
                params.extend([query.result, 1 if query.result == "correct" else 0])
            else:
                conditions.append("n.result = ?")
                params.append(query.result)
        if query.mastery_path_id:
            conditions.append("n.mastery_path_id = ?")
            params.append(query.mastery_path_id)
        if query.knowledge_point_id:
            conditions.append("n.knowledge_point_id IN (SELECT value FROM json_each(?))")
            params.append(json.dumps([query.knowledge_point_id, *kc_ids]))
        if query.grade_band:
            conditions.append("n.grade_band = ?")
            params.append(query.grade_band)
        if query.subject_id:
            conditions.append("n.subject_id = ?")
            params.append(query.subject_id)
        if query.module_id:
            conditions.append("n.module_id = ?")
            params.append(query.module_id)
        if query.source:
            conditions.append("n.source = ?")
            params.append(query.source)
        if query.material_id:
            conditions.append("n.material_id = ?")
            params.append(query.material_id)
        if query.section_id:
            conditions.append("n.section_id = ?")
            params.append(query.section_id)
        if query.resolved is not None:
            conditions.append("n.resolved = ?")
            params.append(1 if query.resolved else 0)
        if query.score_trend:
            conditions.append("n.score_trend = ?")
            params.append(query.score_trend)
        if query.session_id is not None:
            conditions.append("n.session_id = ?")
            params.append(query.session_id)
        if query.session_ids is not None:
            # Only the placeholder shape is interpolated; session ids remain
            # bound parameters. ``IN (NULL)`` is the explicit empty-set case.
            placeholders = ",".join("?" for _ in query.session_ids) or "NULL"
            conditions.append(f"n.session_id IN ({placeholders})")
            params.extend(query.session_ids)
        if query.search:
            # ESCAPE so a learner searching for "50%" or "a_b" gets literal
            # matches instead of the wildcards those characters would be.
            needle = f"%{_escape_like(query.search)}%"
            conditions.append(
                "(n.question LIKE ? ESCAPE '\\' OR n.user_answer LIKE ? ESCAPE '\\' "
                "OR n.correct_answer LIKE ? ESCAPE '\\' OR n.explanation LIKE ? ESCAPE '\\')"
            )
            params.extend([needle] * 4)

        join_sql = "".join(joins)
        where_sql = (" WHERE " + " AND ".join(conditions)) if conditions else ""
        return join_sql, where_sql, params

    @staticmethod
    def _load_categories_for(
        conn: sqlite3.Connection, entry_ids: list[int]
    ) -> dict[int, list[dict[str, Any]]]:
        """Fetch every entry's categories in one query (never N+1)."""
        if not entry_ids:
            return {}
        placeholders = ",".join("?" * len(entry_ids))
        rows = conn.execute(
            f"""
            SELECT ec.entry_id, c.id, c.name
            FROM notebook_entry_categories ec
            INNER JOIN notebook_categories c ON c.id = ec.category_id
            WHERE ec.entry_id IN ({placeholders})
            ORDER BY c.name
            """,  # nosec B608 - only `?` placeholders are interpolated; every value binds
            tuple(entry_ids),
        ).fetchall()
        grouped: dict[int, list[dict[str, Any]]] = {}
        for row in rows:
            grouped.setdefault(int(row["entry_id"]), []).append(
                {"id": row["id"], "name": row["name"]}
            )
        return grouped

    @staticmethod
    def _load_practice_for(
        conn: sqlite3.Connection, entry_ids: list[int]
    ) -> dict[int, dict[str, Any]]:
        if not entry_ids:
            return {}
        placeholders = ",".join("?" for _ in entry_ids)
        rows = conn.execute(
            f"""SELECT r.*,
                (SELECT e.answer FROM practice_review_events e WHERE e.entry_id=r.entry_id
                 ORDER BY e.reviewed_at DESC, e.rowid DESC LIMIT 1) AS last_answer,
                (SELECT e.rating FROM practice_review_events e WHERE e.entry_id=r.entry_id
                 ORDER BY e.reviewed_at DESC, e.rowid DESC LIMIT 1) AS last_rating
                FROM practice_review_state r WHERE r.entry_id IN ({placeholders})""",  # nosec B608
            entry_ids,
        ).fetchall()
        return {int(row["entry_id"]): dict(row) for row in rows}

    def _list_notebook_entries_sync(self, query: QuestionBankQuery) -> dict[str, Any]:
        query = query.normalized()
        kc_ids = ()
        if query.knowledge_point_id:
            from deeptutor.services.cognition.identity import normalize_label, scope_keys

            scope = scope_keys(None, None)
            with self._connect() as conn:
                if conn.execute("SELECT 1 FROM sqlite_master WHERE name='kc_aliases'").fetchone():
                    kc_ids = tuple(
                        row[0]
                        for row in conn.execute(
                            """SELECT kc_id FROM kc_objective_links WHERE user_id=? AND workspace_id=?
                           AND path_id=? AND objective_id=?
                           UNION SELECT kc_id FROM kc_aliases WHERE user_id=? AND workspace_id=? AND alias_norm=?""",
                            (
                                *scope,
                                query.mastery_path_id,
                                query.knowledge_point_id,
                                *scope,
                                normalize_label(query.knowledge_point_id),
                            ),
                        )
                    )
        order = "ASC" if query.sort == "oldest" else "DESC"
        with self._connect() as conn:
            join_sql, where_sql, params = self._question_bank_filters(query, kc_ids, conn=conn)
            base = f"""
                SELECT
                    n.id, n.session_id, COALESCE(s.title, '') AS session_title,
                    n.origin_type, n.origin_ref, n.turn_id, n.question_id,
                    n.question, n.question_type, n.options_json,
                    n.correct_answer, n.explanation, n.difficulty,
                    n.user_answer, n.user_answer_images_json, n.source, n.material_id,
                    n.material_title, n.section_id, n.section_title, n.score_trend,
                    n.assessment_type, n.result, n.mastery_path_id, n.knowledge_point_id,
                    n.attempt_count, n.hints_used, n.confidence, n.response_time, n.quality,
                    n.is_correct, n.resolved, n.bookmarked,
                    n.followup_session_id, n.ai_judgment, n.created_at, n.updated_at
                FROM notebook_entries n
                LEFT JOIN sessions s ON s.id = n.session_id{join_sql}
            """  # nosec B608 - join_sql/where_sql are literal fragments; every value binds via ?
            count_sql = (
                # join_sql/where_sql are literal fragments; every value binds via ?
                f"SELECT COUNT(*) AS cnt FROM notebook_entries n{join_sql}{where_sql}"  # nosec B608
            )
            total_row = conn.execute(count_sql, tuple(params)).fetchone()
            total = int(total_row["cnt"]) if total_row else 0
            rows = conn.execute(
                base
                + where_sql
                # ``n.id`` breaks ties: a batch upserted in one call shares a
                # created_at, and an unstable order duplicates/drops rows across pages.
                + f" ORDER BY n.created_at {order}, n.id {order} LIMIT ? OFFSET ?",
                tuple(params) + (query.limit, query.offset),
            ).fetchall()
            items = [self._serialize_notebook_entry(r) for r in rows]
            grouped = self._load_categories_for(conn, [int(i["id"]) for i in items])
            practice = self._load_practice_for(conn, [int(i["id"]) for i in items])
            kc_ids = sorted(
                {
                    str(i.get("knowledge_point_id") or "").strip()
                    for i in items
                    if str(i.get("knowledge_point_id") or "").strip()
                }
            )
            kc_label_map: dict[str, str] = {}
            if kc_ids:
                has_kcr = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='kc_registry'"
                ).fetchone()
                if has_kcr:
                    placeholders = ",".join("?" for _ in kc_ids)
                    for kr in conn.execute(
                        f"SELECT kc_id, label FROM kc_registry WHERE kc_id IN ({placeholders})",  # nosec B608
                        tuple(kc_ids),
                    ).fetchall():
                        kc_label_map[str(kr["kc_id"])] = str(kr["label"])
        from deeptutor.services.practice.learner_model import humanize_machine_kc_label

        for item in items:
            item["categories"] = grouped.get(int(item["id"]), [])
            item["practice"] = practice.get(int(item["id"]))
            kid = str(item.get("knowledge_point_id") or "").strip()
            item["kc_label"] = humanize_machine_kc_label(
                kc_label_map.get(kid, kid),
                material_title=str(item.get("material_title") or ""),
                section_title=str(item.get("section_title") or ""),
            )
        return {"items": items, "total": total}

    async def list_notebook_navigation(
        self,
        *,
        allowed_material_ids: Sequence[str] | set[str] | frozenset[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Read small question identities for navigation, without hydrating answers.

        Uses the same recycle predicate as the Question Bank. No new schema or
        migration: old entry IDs remain the IDs used by practice and review.
        """
        eff_allowed = frozenset(allowed_material_ids) if allowed_material_ids is not None else None

        def read() -> list[dict[str, Any]]:
            from deeptutor.multi_user.learning_access import notebook_entry_acl_sql

            acl_sql, acl_params = notebook_entry_acl_sql(eff_allowed, alias="notebook_entries")
            with self._connect() as conn:
                return [
                    dict(row)
                    for row in conn.execute(
                        # Only a fixed table alias and parameterized ACL predicate are interpolated.
                        "SELECT id, substr(question, 1, 160) AS question, created_at, updated_at "  # nosec B608
                        "FROM notebook_entries WHERE "
                        + _NOT_RECYCLED_ENTRY_SQL.format(entries="notebook_entries")
                        + acl_sql
                        + " ORDER BY updated_at DESC, id DESC",
                        tuple(acl_params),
                    ).fetchall()
                ]

        return await self._run(read)

    async def list_notebook_entries(
        self,
        category_id: int | None = None,
        bookmarked: bool | None = None,
        is_correct: bool | None = None,
        limit: int = 50,
        offset: int = 0,
        *,
        session_id: str | None = None,
        session_ids: Sequence[str] | None = None,
        allowed_material_ids: Sequence[str] | None = None,
        source: str = "",
        material_id: str = "",
        section_id: str = "",
        assessment_type: str = "",
        result: str = "",
        mastery_path_id: str = "",
        knowledge_point_id: str = "",
        grade_band: str = "",
        subject_id: str = "",
        module_id: str = "",
        resolved: bool | None = None,
        score_trend: str = "",
        search: str = "",
        uncategorized: bool = False,
        mistakes_only: bool = False,
        sort: str = "recent",
    ) -> dict[str, Any]:
        """List question-bank entries. Every row carries its categories."""
        return await self._run(
            self._list_notebook_entries_sync,
            QuestionBankQuery(
                category_id=category_id,
                mistakes_only=mistakes_only,
                uncategorized=uncategorized,
                bookmarked=bookmarked,
                is_correct=is_correct,
                source=source,
                material_id=material_id,
                section_id=section_id,
                assessment_type=assessment_type,
                result=result,
                mastery_path_id=mastery_path_id,
                knowledge_point_id=knowledge_point_id,
                grade_band=grade_band,
                subject_id=subject_id,
                module_id=module_id,
                resolved=resolved,
                score_trend=score_trend,
                search=search,
                session_id=session_id,
                session_ids=session_ids,
                allowed_material_ids=allowed_material_ids,
                sort=sort,
                limit=limit,
                offset=offset,
            ),
        )

    def _question_bank_stats_sync(
        self,
        session_ids: Sequence[str] | None = None,
        allowed_material_ids: Sequence[str] | None = None,
    ) -> dict[str, int]:
        with self._connect() as conn:
            # Same ``None`` vs ``[]`` contract as the listing: absent means "do
            # not scope", empty means "scoped to nothing". The rail's counts sit
            # beside the list, so anything the list excludes must not be counted
            # here either.
            where = "WHERE " + _NOT_RECYCLED_ENTRY_SQL.format(entries="notebook_entries")
            params: list[str] = []
            if session_ids is not None:
                placeholders = ",".join("?" for _ in session_ids) or "NULL"
                where += f" AND session_id IN ({placeholders})"
                params = list(session_ids)
            scope, scope_params = _bank_scope(allowed_material_ids)
            where += f" AND {scope}"
            params.extend(scope_params)
            row = conn.execute(
                f"""
                SELECT
                    COUNT(*) AS total,
                    COALESCE(SUM(CASE WHEN is_correct = 0 AND {_GRADED_RESULT_SQL_UNALIASED} THEN 1 ELSE 0 END), 0) AS wrong,
                    COALESCE(SUM(CASE WHEN is_correct = 0 AND resolved = 0 AND {_GRADED_RESULT_SQL_UNALIASED} THEN 1 ELSE 0 END), 0) AS unresolved,
                    COALESCE(SUM(CASE WHEN bookmarked = 1 THEN 1 ELSE 0 END), 0) AS bookmarked,
                    COALESCE(SUM(
                        CASE WHEN NOT EXISTS (
                            SELECT 1 FROM notebook_entry_categories ec
                            WHERE ec.entry_id = notebook_entries.id
                        ) THEN 1 ELSE 0 END
                    ), 0) AS uncategorized
                FROM notebook_entries
                {where}
                """,  # noqa: S608  # nosec B608 - placeholders only; every value stays bound
                params,
            ).fetchone()
        if row is None:
            return {
                "total": 0,
                "wrong": 0,
                "unresolved": 0,
                "bookmarked": 0,
                "uncategorized": 0,
            }
        return {
            "total": int(row["total"]),
            "wrong": int(row["wrong"]),
            "unresolved": int(row["unresolved"]),
            "bookmarked": int(row["bookmarked"]),
            "uncategorized": int(row["uncategorized"]),
        }

    def has_question_bank_entries(self) -> bool:
        """Whether the bank holds anything at all — the tool's mount gate.

        Deliberately synchronous: tool composition runs inside a sync
        policy function, and a bool probe is one indexed row read. Fails
        closed so a missing/locked db never mounts a tool with no data.
        """
        try:
            with self._connect() as conn:
                row = conn.execute("SELECT 1 FROM notebook_entries LIMIT 1").fetchone()
            return row is not None
        except Exception:
            return False

    async def question_bank_stats(
        self,
        session_ids: Sequence[str] | None = None,
        allowed_material_ids: Sequence[str] | None = None,
    ) -> dict[str, int]:
        """Counts behind the bank's filter chips (and the agent's overview)."""
        return await self._run(
            self._question_bank_stats_sync,
            None if session_ids is None else tuple(session_ids),
            None if allowed_material_ids is None else tuple(sorted(set(allowed_material_ids))),
        )

    def _list_question_bank_materials_sync(
        self,
        session_ids: Sequence[str] | None = None,
    ) -> list[dict[str, Any]]:
        where = "material_id != '' AND " + _NOT_RECYCLED_ENTRY_SQL.format(
            entries="notebook_entries"
        )
        params: list[str] = []
        if session_ids is not None:
            placeholders = ",".join("?" for _ in session_ids) or "NULL"
            where += f" AND session_id IN ({placeholders})"
            params.extend(session_ids)
        scope, scope_params = _bank_scope()
        where += f" AND {scope}"
        params.extend(scope_params)
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    source,
                    material_id,
                    COALESCE(NULLIF(MAX(material_title), ''), material_id, 'Unnamed material') AS material_title,
                    COUNT(*) AS entry_count,
                    COALESCE(SUM(CASE WHEN is_correct = 0 AND resolved = 0 AND {_GRADED_RESULT_SQL_UNALIASED} THEN 1 ELSE 0 END), 0) AS unresolved_count
                FROM notebook_entries
                WHERE {where}
                GROUP BY source, material_id
                ORDER BY material_title COLLATE NOCASE
                """,  # nosec B608 - only placeholder shape is interpolated
                params,
            ).fetchall()
        return [dict(row) for row in rows]

    async def list_question_bank_materials(
        self,
        session_ids: Sequence[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Distinct materials for review filters, with wrong-review counts."""
        return await self._run(
            self._list_question_bank_materials_sync,
            None if session_ids is None else tuple(session_ids),
        )

    def _get_notebook_entry_sync(self, entry_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    n.*, COALESCE(s.title, '') AS session_title
                FROM notebook_entries n
                LEFT JOIN sessions s ON s.id = n.session_id
                WHERE n.id = ?
                """,
                (entry_id,),
            ).fetchone()
            if row is None:
                return None
            entry = self._serialize_notebook_entry(row)
            entry["practice"] = self._load_practice_for(conn, [entry_id]).get(entry_id)
            cats = conn.execute(
                """
                SELECT c.id, c.name
                FROM notebook_categories c
                INNER JOIN notebook_entry_categories ec ON ec.category_id = c.id
                WHERE ec.entry_id = ?
                ORDER BY c.name
                """,
                (entry_id,),
            ).fetchall()
            entry["categories"] = [{"id": c["id"], "name": c["name"]} for c in cats]
            kid = str(entry.get("knowledge_point_id") or "").strip()
            kc_label = kid
            if kid:
                has_kcr = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='kc_registry'"
                ).fetchone()
                if has_kcr:
                    krow = conn.execute(
                        "SELECT label FROM kc_registry WHERE kc_id = ? LIMIT 1",
                        (kid,),
                    ).fetchone()
                    if krow and str(krow["label"] or "").strip():
                        kc_label = str(krow["label"]).strip()
            entry["kc_label"] = kc_label
        return entry

    async def get_notebook_entry(self, entry_id: int) -> dict[str, Any] | None:
        return await self._run(self._get_notebook_entry_sync, entry_id)

    def _get_notebook_entries_batch_sync(
        self, entry_ids: Sequence[int]
    ) -> dict[int, dict[str, Any]]:
        clean_ids = [int(eid) for eid in dict.fromkeys(entry_ids)]
        if not clean_ids:
            return {}
        ph = ",".join("?" for _ in clean_ids)
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    n.*, COALESCE(s.title, '') AS session_title
                FROM notebook_entries n
                LEFT JOIN sessions s ON s.id = n.session_id
                WHERE n.id IN ({ph})
                """,  # nosec B608 - only placeholder shape is interpolated
                clean_ids,
            ).fetchall()
            if not rows:
                return {}
            practice_map = self._load_practice_for(conn, clean_ids)
            cats_by_id: dict[int, list[dict[str, Any]]] = {}
            for crow in conn.execute(
                f"""
                SELECT ec.entry_id, c.id, c.name
                FROM notebook_categories c
                INNER JOIN notebook_entry_categories ec ON ec.category_id = c.id
                WHERE ec.entry_id IN ({ph})
                ORDER BY c.name
                """,  # nosec B608
                clean_ids,
            ).fetchall():
                cats_by_id.setdefault(int(crow["entry_id"]), []).append(
                    {"id": crow["id"], "name": crow["name"]}
                )
            entries: dict[int, dict[str, Any]] = {}
            kcs: set[str] = set()
            for row in rows:
                item = self._serialize_notebook_entry(row)
                eid = int(item["id"])
                item["practice"] = practice_map.get(eid)
                item["categories"] = cats_by_id.get(eid, [])
                kid = str(item.get("knowledge_point_id") or "").strip()
                if kid:
                    kcs.add(kid)
                entries[eid] = item
            kc_labels: dict[str, str] = {}
            if kcs:
                has_kcr = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='kc_registry'"
                ).fetchone()
                if has_kcr:
                    kph = ",".join("?" for _ in kcs)
                    for krow in conn.execute(
                        f"SELECT kc_id, label FROM kc_registry WHERE kc_id IN ({kph})",  # nosec B608
                        list(kcs),
                    ).fetchall():
                        if krow["label"] and str(krow["label"]).strip():
                            kc_labels[str(krow["kc_id"])] = str(krow["label"]).strip()
            for item in entries.values():
                kid = str(item.get("knowledge_point_id") or "").strip()
                item["kc_label"] = kc_labels.get(kid, kid)
            return entries

    async def get_notebook_entries_batch(
        self, entry_ids: Sequence[int]
    ) -> dict[int, dict[str, Any]]:
        return await self._run(self._get_notebook_entries_batch_sync, entry_ids)

    def _find_notebook_entry_sync(
        self,
        session_id: str,
        question_id: str,
        turn_id: str | None = None,
    ) -> dict[str, Any] | None:
        # A missing turn_id only ever matches the legacy namespace (rows
        # persisted before turn scoping, migrated with turn_id=''). It must
        # never fall back to other turns' rows: positional question ids
        # (``q_1``..``q_N``) repeat across quizzes in one session, so a
        # cross-turn match would leak a previous quiz's answers into a new
        # quiz (issues #487 / #677).
        return self._find_notebook_entry_by_origin_sync(
            "conversation",
            session_id,
            question_id,
            turn_id,
        )

    async def find_notebook_entry(
        self,
        session_id: str,
        question_id: str,
        turn_id: str | None = None,
    ) -> dict[str, Any] | None:
        return await self._run(self._find_notebook_entry_sync, session_id, question_id, turn_id)

    def _find_notebook_entry_by_origin_sync(
        self,
        origin_type: str,
        origin_ref: str,
        question_id: str,
        turn_id: str | None = None,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT n.*, COALESCE(s.title, '') AS session_title
                FROM notebook_entries n
                LEFT JOIN sessions s ON s.id = n.session_id
                WHERE n.origin_type = ?
                  AND n.origin_ref = ?
                  AND n.turn_id = ?
                  AND n.question_id = ?
                """,
                (origin_type, origin_ref, turn_id if turn_id is not None else "", question_id),
            ).fetchone()
            if row is None:
                return None
            entry = self._serialize_notebook_entry(row)
            kid = str(entry.get("knowledge_point_id") or "").strip()
            kc_label = kid
            if kid:
                has_kcr = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='kc_registry'"
                ).fetchone()
                if has_kcr:
                    krow = conn.execute(
                        "SELECT label FROM kc_registry WHERE kc_id = ? LIMIT 1",
                        (kid,),
                    ).fetchone()
                    if krow and str(krow["label"] or "").strip():
                        kc_label = str(krow["label"]).strip()
            entry["kc_label"] = kc_label
            return entry

    async def find_notebook_entry_by_origin(
        self,
        origin_type: str,
        origin_ref: str,
        question_id: str,
        turn_id: str | None = None,
    ) -> dict[str, Any] | None:
        return await self._run(
            self._find_notebook_entry_by_origin_sync,
            origin_type,
            origin_ref,
            question_id,
            turn_id,
        )

    def _update_notebook_entry_sync(self, entry_id: int, updates: dict[str, Any]) -> bool:
        allowed = {
            "bookmarked",
            "followup_session_id",
            "user_answer",
            "is_correct",
            "ai_judgment",
            "resolved",
        }
        fields = {k: v for k, v in updates.items() if k in allowed}
        if not fields:
            return False
        fields["updated_at"] = time.time()
        if "bookmarked" in fields:
            fields["bookmarked"] = 1 if fields["bookmarked"] else 0
        if "is_correct" in fields:
            if fields["is_correct"] is None:
                fields["result"] = "ungraded"
            else:
                fields["is_correct"] = 1 if fields["is_correct"] else 0
                fields["result"] = "correct" if fields["is_correct"] else "incorrect"
        if "resolved" in fields:
            fields["resolved"] = 1 if fields["resolved"] else 0
        set_clause = ", ".join(f"{k} = ?" for k in fields)
        scope, params = _bank_scope()
        values = [*fields.values(), entry_id, *params]
        with self._connect() as conn:
            cur = conn.execute(
                f"UPDATE notebook_entries SET {set_clause} WHERE id = ? AND {scope}",  # nosec B608
                tuple(values),
            )
            conn.commit()
        return cur.rowcount > 0

    async def update_notebook_entry(self, entry_id: int, updates: dict[str, Any]) -> bool:
        return await self._run(self._update_notebook_entry_sync, entry_id, updates)

    def _delete_notebook_entry_sync(self, entry_id: int) -> bool:
        with self._connect() as conn:
            from deeptutor.services.practice.sync_identity import record_card_deletions

            conn.execute("BEGIN IMMEDIATE")
            acl, params = _bank_scope()
            row = conn.execute(
                f"SELECT * FROM notebook_entries WHERE id=? AND {acl}",  # nosec B608
                (entry_id, *params),
            ).fetchone()
            if row is None:
                return False
            record_card_deletions(conn, [row])
            existing_tables = {
                str(r[0])
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name IN ('practice_step_diagnoses', 'practice_attempt_artifacts', 'practice_transfer_challenges', 'practice_distractor_misconceptions')"
                ).fetchall()
            }
            if "practice_distractor_misconceptions" in existing_tables:
                if "practice_transfer_challenges" in existing_tables:
                    conn.execute(
                        "DELETE FROM practice_distractor_misconceptions "
                        "WHERE owner_kind = 'transfer' AND owner_id IN ("
                        "SELECT challenge_id FROM practice_transfer_challenges WHERE entry_id = ?)",
                        (entry_id,),
                    )
                conn.execute(
                    "DELETE FROM practice_distractor_misconceptions "
                    "WHERE owner_kind IN ('entry', 'step_check') AND owner_id = ?",
                    (str(entry_id),),
                )
            if "practice_step_diagnoses" in existing_tables:
                conn.execute("DELETE FROM practice_step_diagnoses WHERE entry_id = ?", (entry_id,))
            if "practice_attempt_artifacts" in existing_tables:
                conn.execute("DELETE FROM practice_attempt_artifacts WHERE entry_id = ?", (entry_id,))
            if "practice_transfer_challenges" in existing_tables:
                conn.execute(
                    "DELETE FROM practice_transfer_challenges WHERE entry_id = ?", (entry_id,)
                )
            from deeptutor.services.practice.closed_book import cancel_entry_retests

            cancel_entry_retests(conn, entry_id, time.time())
            cur = conn.execute("DELETE FROM notebook_entries WHERE id=?", (entry_id,))
            conn.commit()
        if cur.rowcount > 0:
            try:
                from deeptutor.services.practice.attempt_artifacts import cleanup_entry_scratchpads

                cleanup_entry_scratchpads(self.db_path, [entry_id])
            except Exception:  # noqa: BLE001
                pass
        return cur.rowcount > 0

    async def delete_notebook_entry(self, entry_id: int) -> bool:
        return await self._run(self._delete_notebook_entry_sync, entry_id)
