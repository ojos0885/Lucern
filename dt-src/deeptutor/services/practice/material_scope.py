"""Material visibility shared by the question bank and its review inbox."""

from __future__ import annotations

import sqlite3
from typing import Literal

from deeptutor.multi_user.learning_access import (
    assigned_reading_material_ids,
    notebook_entry_acl_sql,
)


def material_scope_bindings(allowed: set[str] | None) -> dict[str, str | bool]:
    """Bound parameters for static SQL that includes sourceless personal records."""
    import json

    return {"unrestricted": allowed is None, "permitted": json.dumps(sorted(allowed or ()))}


def material_predicate(
    column: Literal["n.material_id", "material_id", "e.material_id", "c.material_id"],
    allowed: set[str] | None,
) -> tuple[str, tuple[str, ...]]:
    """Personal cards have no source material. All other rows need a current grant."""
    if allowed is None:
        return "1", ()
    ids = ("", *sorted(allowed))
    placeholders = ",".join("?" for _ in ids)
    return f"COALESCE({column}, '') IN ({placeholders})", ids


def staged_predicate(
    allowed_material_ids: set[str] | frozenset[str] | None = None,
    *,
    connection: sqlite3.Connection | None = None,
) -> tuple[str, tuple[str, ...]]:
    allowed = assigned_reading_material_ids()
    if allowed_material_ids is not None:
        allowed = (
            set(allowed_material_ids)
            if allowed is None
            else allowed.intersection(allowed_material_ids)
        )
    if allowed is None:
        return "1", ()
    card, card_params = material_predicate("c.material_id", allowed)
    if (
        connection is not None
        and not connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
    ):
        return f"{card} AND c.committed_entry_id IS NULL", card_params
    entry, entry_params = notebook_entry_acl_sql(allowed, alias="n", leading_and=False)
    # Older drafts can be linked to a notebook entry with different provenance.
    condition = f"""{card} AND (c.committed_entry_id IS NULL OR EXISTS (
        SELECT 1 FROM notebook_entries n WHERE n.id = c.committed_entry_id AND {entry}
    ))"""
    return condition, card_params + tuple(entry_params)


def assert_staged_access(conn: sqlite3.Connection, draft_ids: list[str]) -> None:
    condition, params = staged_predicate(connection=conn)
    if not params or not draft_ids:
        return
    placeholders = ",".join("?" for _ in draft_ids)
    denied = conn.execute(
        f"SELECT 1 FROM practice_staged_cards c WHERE c.draft_id IN ({placeholders}) "
        f"AND NOT ({condition}) LIMIT 1",
        (*draft_ids, *params),
    ).fetchone()
    if denied:
        raise PermissionError("This card's source material is no longer assigned.")
