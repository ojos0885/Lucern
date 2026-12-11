"""Incremental conversion of legacy card identities and review history in one workspace."""

import json
import re
import sqlite3
import time

from .identity import follow_kc, normalize_label, resolve_or_mint_kc, scope_keys
from .practice import record_review, reverse_review
from .schema import ensure_cognition_schema
from .store import _rows


def read_path_catalog(database):
    """Read and release the named Mastery database before writing the chat database."""
    from contextlib import closing
    from pathlib import Path

    from deeptutor.learning.models import LearningModule

    if database is None or not Path(database).is_file():
        return {}
    catalog = {}
    with closing(
        sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True)
    ) as source:
        if not source.execute("SELECT 1 FROM sqlite_master WHERE name='mastery_paths'").fetchone():
            return {}
        for path, data in source.execute("SELECT path_id,state_json FROM mastery_paths"):
            state = json.loads(data)
            catalog[path] = (
                [LearningModule.model_validate(module) for module in state.get("modules", [])],
                set(),
            )
        if source.execute(
            "SELECT 1 FROM sqlite_master WHERE name='mastery_topic_sources'"
        ).fetchone():
            for path, material in source.execute(
                "SELECT path_id,external_id FROM mastery_topic_sources WHERE kind='book' AND external_id!=''"
            ):
                if path in catalog:
                    catalog[path][1].add(material)
    return catalog


def migrate_workspace_cognition(
    conn: sqlite3.Connection, *, user_id, workspace_id, path_catalog=None
):
    user, workspace = scope_keys(user_id, workspace_id)
    ensure_cognition_schema(conn)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "notebook_entries" not in tables:
        return 0
    changed = 0
    conn.execute("SAVEPOINT cognitive_backfill")
    try:
        conn.execute("UPDATE cognitive_kcs SET updated_at=updated_at WHERE 0")
        from .identity import _OBJECTIVE
        from .objectives import register_objectives

        for path, (modules, _) in (path_catalog or {}).items():
            register_objectives(
                conn, user_id=user, workspace_id=workspace, path_id=path, modules=modules
            )
            for module in modules:
                for kp in module.knowledge_points:
                    kc = conn.execute(
                        "SELECT kc_id FROM kc_objective_links WHERE user_id=? AND workspace_id=? AND path_id=? AND objective_id=? ORDER BY is_primary DESC LIMIT 1",
                        (user, workspace, path, kp.id),
                    ).fetchone()[0]
                    alias = f"{path}:{kp.id}" if _OBJECTIVE.fullmatch(kp.id) else kp.id
                    conn.execute(
                        """INSERT OR IGNORE INTO kc_aliases(user_id,workspace_id,alias_norm,kc_id,alias_kind,created_at,updated_at)
                        VALUES(?,?,?,?,'legacy_kp_id',?,?)""",
                        (user, workspace, normalize_label(alias), kc, time.time(), time.time()),
                    )
        if "kc_registry" in tables:
            for old in _rows(conn.execute("SELECT * FROM kc_registry")):
                old_id = old["kc_id"]
                if follow_kc(conn, user, workspace, old_id) or not re.fullmatch(
                    r"kc_[0-9a-f]{10}", old_id
                ):
                    continue
                label = old.get("label") or old_id
                tier = old.get("refinement_tier") or "rule"
                if tier not in {"rule", "user", "llm", "structured", "mastery", "coarse"}:
                    tier = "rule"
                new = resolve_or_mint_kc(
                    conn, user_id=user, workspace_id=workspace, label=label, refinement_tier=tier
                )
                conn.execute(
                    """INSERT OR IGNORE INTO kc_aliases(user_id,workspace_id,alias_norm,kc_id,alias_kind,created_at,updated_at)
                    VALUES(?,?,?,?,'legacy_kc_id',?,?)""",
                    (user, workspace, normalize_label(old_id), new, time.time(), time.time()),
                )
                if old.get("initial_prior") is not None:
                    conn.execute(
                        "UPDATE cognitive_kcs SET initial_prior=? WHERE kc_id=?",
                        (min(0.85, max(0.05, float(old["initial_prior"]))), new),
                    )
        from deeptutor.multi_user.learning_access import notebook_entry_material_sql

        rows = _rows(
            conn.execute(
                f"SELECT n.*, {notebook_entry_material_sql('n')} AS effective_material FROM notebook_entries n ORDER BY n.id"  # nosec B608
            )
        )
        entries = {}
        for entry in rows:
            if entry.get("deleted_at"):
                continue
            entry["material_id"] = entry.pop("effective_material")
            raw = entry.get("knowledge_point_id") or ""
            path = entry.get("mastery_path_id") or ""
            if path and path == entry.get("material_id"):
                sources = (path_catalog or {}).get(path, ([], set()))[1]
                material = next(iter(sources)) if len(sources) == 1 else ""
                conn.execute(
                    "UPDATE notebook_entries SET material_id=? WHERE id=?", (material, entry["id"])
                )
                entry["material_id"] = material
            if not follow_kc(conn, user, workspace, raw):
                old = (
                    conn.execute("SELECT label FROM kc_registry WHERE kc_id=?", (raw,)).fetchone()
                    if raw and "kc_registry" in tables
                    else None
                )
                local = bool(re.fullmatch(r"kp[-_]\d+(?:[-_]\d+)*", raw))
                from deeptutor.services.practice.learner_model import assign_canonical_kc_in_conn

                legacy_label = old[0] if old else raw
                kc, label = assign_canonical_kc_in_conn(
                    conn,
                    raw_tag=raw if local else legacy_label,
                    question=entry.get("question") or "",
                    explanation=entry.get("explanation") or "",
                    section_title=entry.get("section_title") or "",
                    material_title=entry.get("material_title") or "",
                    mastery_path_id=path,
                    allow_mastery_lookup=False,
                )
                if not kc:
                    continue
                if raw and raw != kc and not local:
                    conn.execute(
                        """INSERT OR IGNORE INTO kc_aliases(user_id,workspace_id,alias_norm,kc_id,alias_kind,created_at,updated_at)
                                 VALUES(?,?,?,?,'legacy_kc_id',?,?)""",
                        (user, workspace, normalize_label(raw), kc, time.time(), time.time()),
                    )
                conn.execute(
                    "UPDATE notebook_entries SET knowledge_point_id=? WHERE id=?", (kc, entry["id"])
                )
                entry["knowledge_point_id"] = kc
                changed += 1
            entries[entry["id"]] = entry
        if "kc_aliases_legacy_v1" in tables:
            for alias, legacy, source, updated in conn.execute(
                "SELECT alias_norm,canonical_kc_id,source,updated_at FROM kc_aliases_legacy_v1"
            ):
                row = conn.execute(
                    """SELECT kc_id FROM kc_aliases WHERE user_id=? AND workspace_id=? AND alias_norm=?
                         AND alias_kind='legacy_kc_id' LIMIT 1""",
                    (user, workspace, normalize_label(legacy)),
                ).fetchone()
                kc = follow_kc(conn, user, workspace, legacy) or (row[0] if row else None)
                if kc and not re.fullmatch(r"kp_\d+_\d+", alias):
                    conn.execute(
                        """INSERT OR IGNORE INTO kc_aliases(user_id,workspace_id,alias_norm,kc_id,alias_kind,created_at,updated_at)
                             VALUES(?,?,?,?,?,?,?)""",
                        (
                            user,
                            workspace,
                            normalize_label(alias),
                            kc,
                            "user_correction" if source == "user_correction" else "synonym",
                            updated,
                            updated,
                        ),
                    )
        if "practice_review_events" in tables:
            for historic in _rows(
                conn.execute("SELECT * FROM practice_review_events ORDER BY reviewed_at,rowid")
            ):
                entry = entries.get(historic["entry_id"])
                if not entry:
                    continue
                request = historic["request_id"]
                if conn.execute(
                    "SELECT 1 FROM cognitive_evidence_log WHERE user_id=? AND workspace_id=? AND source_ref_id=? LIMIT 1",
                    (user, workspace, request),
                ).fetchone():
                    continue
                try:
                    outcome = json.loads(historic["outcome_json"] or "{}")
                except ValueError:
                    continue
                if outcome.get("correct") not in (True, False) or historic["rating"] not in {
                    "again",
                    "hard",
                    "good",
                    "easy",
                }:
                    continue
                record_review(
                    conn,
                    user_id=user,
                    workspace_id=workspace,
                    entry=entry,
                    request_id=request,
                    rating=historic["rating"],
                    outcome=outcome,
                    now=historic["reviewed_at"],
                    hint_level=historic.get("hint_level_used", 0),
                    revealed=bool(historic.get("answer_revealed")),
                    kind="qualitative_rubric"
                    if outcome.get("pending_confirmation")
                    else "fsrs_review",
                )
                if historic.get("undone_at") is not None:
                    reverse_review(
                        conn,
                        user_id=user,
                        workspace_id=workspace,
                        request_id=request,
                        now=historic["undone_at"],
                    )
        return changed
    except BaseException:
        conn.execute("ROLLBACK TO cognitive_backfill")
        raise
    finally:
        conn.execute("RELEASE cognitive_backfill")


def migrate_current_workspace_once(store, *, user_id, workspace_id):
    """Backfill a legacy database only from its resolved account and workspace."""
    from .preferences import _ensure

    scope = (user_id, workspace_id)
    if scope in getattr(store, "_migrated_cognition_scopes", ()):
        return
    from deeptutor.learning.storage import LearningStore

    with store._connect() as conn:
        _ensure(conn)
        finished = conn.execute(
            "SELECT 1 FROM workspace_preferences WHERE user_id=? AND workspace_id=? AND key='cognition_backfill_v1'",
            scope,
        ).fetchone()
    catalog = (
        {}
        if finished
        else read_path_catalog(getattr(LearningStore, "default_db_path", lambda: None)())
    )
    with store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _ensure(conn)
        finished = conn.execute(
            "SELECT 1 FROM workspace_preferences WHERE user_id=? AND workspace_id=? AND key='cognition_backfill_v1'",
            scope,
        ).fetchone()
        if not finished:
            migrate_workspace_cognition(
                conn, user_id=user_id, workspace_id=workspace_id, path_catalog=catalog
            )
            conn.execute(
                "INSERT INTO workspace_preferences VALUES(?,?,'cognition_backfill_v1','true')",
                scope,
            )
    if not hasattr(store, "_migrated_cognition_scopes"):
        store._migrated_cognition_scopes = set()
    store._migrated_cognition_scopes.add(scope)
