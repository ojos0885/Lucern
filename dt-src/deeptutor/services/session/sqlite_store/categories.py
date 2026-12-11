"""Notebook category CRUD and entry-category linking."""

from __future__ import annotations

from collections.abc import Sequence
import sqlite3
import time
from typing import Any

from deeptutor.multi_user.learning_access import (
    assigned_reading_material_ids,
    notebook_entry_acl_sql,
)

from .common import _NOT_RECYCLED_ENTRY_SQL


class SQLiteCategoriesMixin:
    """Manage user-defined notebook categories and their entry links."""

    # ── Notebook categories ────────────────────────────────────────

    @staticmethod
    def _name_taken(conn: sqlite3.Connection, name: str, *, excluding: int | None = None) -> bool:
        """Whether a category already claims this name, ignoring case.

        The table's UNIQUE index is case-sensitive, so "Math" and "math"
        both fit — but they read as one pile to a learner, and the agent
        resolves names case-insensitively, so it would file into the first
        and report a name the learner sees twice in the rail.
        """
        row = conn.execute(
            "SELECT id FROM notebook_categories WHERE name = ? COLLATE NOCASE",
            (name.strip(),),
        ).fetchone()
        return row is not None and (excluding is None or int(row["id"]) != excluding)

    def _create_category_sync(self, name: str) -> dict[str, Any]:
        now = time.time()
        cleaned = name.strip()
        with self._connect() as conn:
            if self._name_taken(conn, cleaned):
                raise ValueError(f"A category named {cleaned!r} already exists.")
            cur = conn.execute(
                "INSERT INTO notebook_categories (name, created_at) VALUES (?, ?)",
                (cleaned, now),
            )
            conn.commit()
        return {"id": int(cur.lastrowid), "name": cleaned, "created_at": now}

    async def create_category(self, name: str) -> dict[str, Any]:
        return await self._run(self._create_category_sync, name)

    def _list_categories_sync(
        self,
        session_ids: Sequence[str] | None = None,
        allowed_material_ids: Sequence[str] | None = None,
    ) -> list[dict[str, Any]]:
        # The scope narrows the *count*, never the list: a category the learner
        # created still exists inside a course that has not filled it yet, and
        # dropping the row would make it look deleted. Hence the condition rides
        # on the join instead of a WHERE clause.
        not_recycled = _NOT_RECYCLED_ENTRY_SQL.format(entries="e")
        join = f"LEFT JOIN notebook_entries e ON e.id = ec.entry_id AND {not_recycled}"
        params: list[str] = []
        if session_ids is not None:
            placeholders = ",".join("?" for _ in session_ids) or "NULL"
            join += f" AND e.session_id IN ({placeholders})"
            params.extend(session_ids)
        allowed = assigned_reading_material_ids()
        if allowed_material_ids is not None:
            requested = set(allowed_material_ids)
            allowed = requested if allowed is None else allowed.intersection(requested)
        acl_sql, grants = notebook_entry_acl_sql(allowed, alias="e")
        join += acl_sql
        params.extend(grants)
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT c.id, c.name, c.created_at,
                       COUNT(e.id) AS entry_count
                FROM notebook_categories c
                LEFT JOIN notebook_entry_categories ec ON ec.category_id = c.id
                {join}
                GROUP BY c.id
                ORDER BY c.name
                """,  # noqa: S608  # nosec B608 - placeholders only; every value stays bound
                params,
            ).fetchall()
        return [
            {
                "id": r["id"],
                "name": r["name"],
                "created_at": float(r["created_at"]),
                "entry_count": int(r["entry_count"]),
            }
            for r in rows
        ]

    async def list_categories(
        self,
        session_ids: Sequence[str] | None = None,
        allowed_material_ids: Sequence[str] | None = None,
    ) -> list[dict[str, Any]]:
        return await self._run(
            self._list_categories_sync,
            None if session_ids is None else tuple(session_ids),
            None if allowed_material_ids is None else tuple(sorted(set(allowed_material_ids))),
        )

    def _rename_category_sync(self, category_id: int, name: str) -> bool:
        cleaned = name.strip()
        with self._connect() as conn:
            # Without this the UNIQUE index raises straight through the
            # router as a 500; a name clash is a request problem, not a bug.
            if self._name_taken(conn, cleaned, excluding=category_id):
                raise ValueError(f"A category named {cleaned!r} already exists.")
            cur = conn.execute(
                "UPDATE notebook_categories SET name = ? WHERE id = ?",
                (cleaned, category_id),
            )
            conn.commit()
        return cur.rowcount > 0

    async def rename_category(self, category_id: int, name: str) -> bool:
        return await self._run(self._rename_category_sync, category_id, name)

    def _delete_category_sync(self, category_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM notebook_categories WHERE id = ?", (category_id,))
            conn.commit()
        return cur.rowcount > 0

    async def delete_category(self, category_id: int) -> bool:
        return await self._run(self._delete_category_sync, category_id)

    def _add_entry_to_category_sync(self, entry_id: int, category_id: int) -> bool:
        with self._connect() as conn:
            try:
                conn.execute(
                    "INSERT OR IGNORE INTO notebook_entry_categories (entry_id, category_id) VALUES (?, ?)",
                    (entry_id, category_id),
                )
                conn.commit()
            except sqlite3.IntegrityError:
                return False
        return True

    async def add_entry_to_category(self, entry_id: int, category_id: int) -> bool:
        return await self._run(self._add_entry_to_category_sync, entry_id, category_id)

    def _remove_entry_from_category_sync(self, entry_id: int, category_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM notebook_entry_categories WHERE entry_id = ? AND category_id = ?",
                (entry_id, category_id),
            )
            conn.commit()
        return cur.rowcount > 0

    async def remove_entry_from_category(self, entry_id: int, category_id: int) -> bool:
        return await self._run(self._remove_entry_from_category_sync, entry_id, category_id)

    def _get_entry_categories_sync(self, entry_id: int) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.id, c.name FROM notebook_categories c
                INNER JOIN notebook_entry_categories ec ON ec.category_id = c.id
                WHERE ec.entry_id = ?
                ORDER BY c.name
                """,
                (entry_id,),
            ).fetchall()
        return [{"id": r["id"], "name": r["name"]} for r in rows]

    async def get_entry_categories(self, entry_id: int) -> list[dict[str, Any]]:
        return await self._run(self._get_entry_categories_sync, entry_id)

    def _link_entries_to_category_sync(
        self, entry_ids: list[int], category_id: int, link: bool
    ) -> int:
        """Add/remove many entries to one category in a single transaction.

        Returns the number of links actually changed, so a caller that asked
        to file 20 questions can tell the learner "18 filed, 2 already there"
        instead of claiming a no-op succeeded.
        """
        if not entry_ids:
            return 0
        with self._connect() as conn:
            exists = conn.execute(
                "SELECT 1 FROM notebook_categories WHERE id = ?", (category_id,)
            ).fetchone()
            if exists is None:
                return 0
            placeholders = ",".join("?" * len(entry_ids))
            # Filter to entries that really exist: a stale id from the agent
            # or a concurrently-deleted row must not abort the whole batch.
            scope, params = notebook_entry_acl_sql(assigned_reading_material_ids(), alias="n")
            known = [
                int(r["id"])
                for r in conn.execute(
                    f"SELECT n.id FROM notebook_entries n WHERE n.id IN ({placeholders}){scope}",  # nosec B608 - only `?` placeholders are interpolated; every value binds
                    (*entry_ids, *params),
                ).fetchall()
            ]
            if not known:
                return 0
            if link:
                cur = conn.executemany(
                    "INSERT OR IGNORE INTO notebook_entry_categories "
                    "(entry_id, category_id) VALUES (?, ?)",
                    [(eid, category_id) for eid in known],
                )
            else:
                cur = conn.executemany(
                    "DELETE FROM notebook_entry_categories WHERE entry_id = ? AND category_id = ?",
                    [(eid, category_id) for eid in known],
                )
            return int(cur.rowcount or 0)

    async def link_entries_to_category(
        self, entry_ids: list[int], category_id: int, *, link: bool = True
    ) -> int:
        return await self._run(
            self._link_entries_to_category_sync, list(entry_ids), category_id, link
        )

    def _find_category_by_name_sync(self, name: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, name, created_at FROM notebook_categories "
                "WHERE name = ? COLLATE NOCASE ORDER BY id LIMIT 1",
                (name.strip(),),
            ).fetchone()
        if row is None:
            return None
        return {"id": int(row["id"]), "name": row["name"], "created_at": float(row["created_at"])}

    async def find_category_by_name(self, name: str) -> dict[str, Any] | None:
        """Look a category up by display name — the only handle an agent has."""
        return await self._run(self._find_category_by_name_sync, name)
