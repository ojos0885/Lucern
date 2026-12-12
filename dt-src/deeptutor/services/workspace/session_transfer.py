"""Lossless SQLite conversation transfer; all numeric references are preserved.

Transfers refuse primary-key conflicts instead of silently renumbering messages
that books or mastery sources may refer to. Source/target updates share one
SQLite transaction. A verified backup is retained by the migration caller.
"""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from typing import Iterable

from deeptutor.services.workspace.models import WorkspaceError
from deeptutor.services.workspace.references import rebind_local_urls


# These tables are part of the notebook entry's history. Older installations
# can lack the optional practice schema. Treat all other incoming edges as
# blockers unless their child rows are themselves in the verified transfer.
_ENTRY_CHILDREN = (
    "notebook_entry_categories",
    "practice_review_state",
    "practice_review_events",
    "practice_hint",
    "practice_hint_usage",
    "practice_mastery_mark",
    "practice_hint_state",
    "practice_appeals",
    "practice_grade_tokens",
    "practice_recall_drafts",
    "practice_confirmation_prompts",
)


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _primary_key(conn, schema, table):
    info = conn.execute(f"PRAGMA {schema}.table_info({_quote(table)})").fetchall()
    return tuple(r["name"] for r in sorted(info, key=lambda r: r["pk"]) if r["pk"])


def _check_dependents(conn, tables, predicates):
    """Check every inbound FK, including composite and implicit primary keys."""
    for child in tables:
        edges = {}
        for edge in conn.execute(f"PRAGMA main.foreign_key_list({_quote(child)})"):
            parent = edge["table"].lower()
            if parent in predicates and parent != "notebook_categories":
                edges.setdefault((parent, edge["id"]), []).append(edge)
        for (parent, _), parts in edges.items():
            keys = _primary_key(conn, "main", parent)
            terms = []
            for part in parts:
                if part["to"] is None and part["seq"] >= len(keys):
                    raise WorkspaceError(f"Invalid foreign key from {child} to {parent}.")
                column = part["to"] or keys[part["seq"]]
                terms.append(f'p.{_quote(column)} = c.{_quote(part["from"])}')
            # A supported table can still have a cross-session reference,
            # e.g. an unselected submission pointing to a selected turn.
            excluded = predicates.get(child, "0")
            query = (
                f"SELECT 1 FROM (SELECT * FROM main.{_quote(parent)} WHERE {predicates[parent]}) p "
                f"JOIN (SELECT * FROM main.{_quote(child)} WHERE NOT COALESCE(({excluded}), 0)) c "
                f"ON {' AND '.join(terms)} LIMIT 1"
            )
            if conn.execute(query).fetchone():
                raise WorkspaceError(f"Cannot move {parent}: untransferred dependent rows in {child}.")


def transfer_sessions(
    source: Path, destination: Path, session_ids: Iterable[str], workspace_id: str
) -> int:
    ids = sorted(set(session_ids))
    if not ids or source.resolve() == destination.resolve():
        return 0
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    SQLiteSessionStore(source)
    SQLiteSessionStore(destination)
    conn = sqlite3.connect(source, timeout=30)
    conn.row_factory = sqlite3.Row
    current_table = "conversation"
    try:
        conn.execute("ATTACH DATABASE ? AS target", (str(destination),))
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("CREATE TEMP TABLE selected_sessions (id TEXT PRIMARY KEY)")
        conn.executemany("INSERT INTO selected_sessions VALUES (?)", [(sid,) for sid in ids])
        selected = "SELECT id FROM selected_sessions"
        live = conn.execute(
            f"SELECT id FROM turns WHERE session_id IN ({selected}) AND status IN ('queued','running','waiting_input') LIMIT 1"  # nosec B608 - fixed tables and local schema; values bound
        ).fetchone()
        if live:
            raise WorkspaceError("Wait for active conversations before migrating data.")
        tables = {
            row[0] for row in conn.execute("SELECT name FROM main.sqlite_schema WHERE type='table'")
        }
        sessions = f"session_id IN ({selected})"
        entries = f"SELECT id FROM main.notebook_entries WHERE {sessions}"
        predicates = {
            "sessions": f"id IN ({selected})",
            "messages": sessions,
            "turns": sessions,
            "turn_submissions": sessions,
            "turn_events": f"turn_id IN (SELECT id FROM main.turns WHERE {sessions})",
            "notebook_categories": (
                "id IN (SELECT category_id FROM main.notebook_entry_categories "
                f"WHERE entry_id IN ({entries}))"
            ),
            "notebook_entries": sessions,
            "assessment_attempts": sessions,
        }
        for table in _ENTRY_CHILDREN:
            if table in tables:
                predicates[table] = f"entry_id IN ({entries})"
        if "practice_implicit_credit_events" in tables:
            predicates["practice_implicit_credit_events"] = (
                f"source_entry_id IN ({entries}) AND target_entry_id IN ({entries})"
            )
        _check_dependents(conn, tables, predicates)
        if "practice_review_state" in predicates and conn.execute(
            f"SELECT 1 FROM target.practice_review_state WHERE entry_id IN ({entries}) LIMIT 1"
        ).fetchone():
            raise WorkspaceError("The destination contains conflicting review state.")
        for table, where in predicates.items():
            current_table = table
            rows = conn.execute(f'SELECT * FROM main."{table}" WHERE {where}').fetchall()  # nosec B608 - fixed tables and local schema; values bound
            if not rows:
                continue
            keys = _primary_key(conn, "main", table)
            if not keys or keys != _primary_key(conn, "target", table):
                raise WorkspaceError(f"Missing or incompatible destination table: {table}.")
            if table == "turn_events":
                keys = ("turn_id", "seq")
            predicate = " AND ".join(f"{_quote(name)}=?" for name in keys)
            columns = rows[0].keys()
            # ``turn_events.id`` is an AUTOINCREMENT surrogate that nothing
            # references. Copying it verbatim collides with unrelated events
            # already in the destination; let the destination allocate a new
            # id while preserving the event's (turn_id, seq) identity.
            insert_columns = [
                name for name in columns if not (table == "turn_events" and name == "id")
            ]
            # Preserve extension/legacy fields instead of silently discarding
            # them when the target was created by a newer schema version.
            target_columns = {
                row[1] for row in conn.execute(f'PRAGMA target.table_info("{table}")')
            }
            for info in conn.execute(f'PRAGMA main.table_info("{table}")').fetchall():
                if info[1] not in target_columns:
                    name = info[1].replace('"', '""')
                    kind = (
                        info[2]
                        if info[2] in {"TEXT", "INTEGER", "REAL", "BLOB", "NUMERIC"}
                        else "TEXT"
                    )
                    conn.execute(f'ALTER TABLE target."{table}" ADD COLUMN "{name}" {kind}')
            column_sql = ",".join(_quote(name) for name in insert_columns)
            placeholders = ",".join("?" for _ in insert_columns)
            insert = f'INSERT INTO target."{table}" ({column_sql}) VALUES ({placeholders})'
            if table == "practice_review_state":
                # The notebook INSERT trigger may just have seeded a default.
                # The preflight above proved that no prior state can be replaced.
                updates = ", ".join(
                    f"{_quote(name)}=excluded.{_quote(name)}"
                    for name in insert_columns if name != "entry_id"
                )
                insert += f" ON CONFLICT(entry_id) DO UPDATE SET {updates}"
            for row in rows:
                values = dict(row)
                values = {
                    key: (
                        rebind_local_urls(value, workspace_id)
                        if isinstance(value, str) and key not in keys
                        else value
                    )
                    for key, value in values.items()
                }
                if table == "turn_submissions":
                    values["workspace_id"] = workspace_id
                if table == "sessions":
                    prefs = json.loads(values.get("preferences_json") or "{}")
                    values["preferences_json"] = json.dumps(
                        {**prefs, "workspace_id": workspace_id}, ensure_ascii=False
                    )
                if table == "notebook_categories":
                    existing = conn.execute(
                        "SELECT * FROM target.notebook_categories WHERE id = ?", (row["id"],)
                    ).fetchone()
                    if existing and dict(existing) == dict(row):
                        continue
                conn.execute(insert, tuple(values[name] for name in insert_columns))
                saved = conn.execute(
                    f'SELECT {column_sql} FROM target."{table}" WHERE {predicate}',  # nosec B608 - fixed tables and local schema; values bound
                    tuple(values[key] for key in keys),
                ).fetchall()
                expected = {name: values[name] for name in insert_columns}
                if len(saved) != 1 or dict(saved[0]) != expected:
                    raise WorkspaceError("The conversation copy could not be verified.")
            count = conn.execute(
                f'SELECT count(*) FROM target."{table}" WHERE {where}'
            ).fetchone()[0]
            if count != len(rows):
                raise WorkspaceError(f"The copied {table} row count does not match.")
        copied = conn.execute(
            f"SELECT count(*) FROM target.sessions WHERE id IN ({selected})"  # nosec B608 - fixed tables and local schema; values bound
        ).fetchone()[0]
        if copied != len(ids):
            raise WorkspaceError("The conversation copy could not be verified.")
        # Notebook and assessment evidence normally survives a conversation
        # deletion by detaching from it. A workspace transfer is different:
        # verified copies now belong to the destination, so remove the source
        # copies explicitly before deleting their conversations.
        conn.execute(
            f"DELETE FROM main.notebook_entries WHERE session_id IN ({selected})"  # nosec B608 - fixed tables and local schema; values bound
        )
        conn.execute(
            f"DELETE FROM main.assessment_attempts WHERE session_id IN ({selected})"  # nosec B608 - fixed tables and local schema; values bound
        )
        conn.execute(f"DELETE FROM main.sessions WHERE id IN ({selected})")  # nosec B608 - fixed tables and local schema; values bound
        conn.commit()
        return copied
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise WorkspaceError(
            f"The destination already contains {current_table} rows with conflicting IDs. Choose an empty workspace."
        ) from exc
    except sqlite3.DatabaseError as exc:
        conn.rollback()
        raise WorkspaceError(f"Could not verify conversation transfer: {exc}") from exc
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
