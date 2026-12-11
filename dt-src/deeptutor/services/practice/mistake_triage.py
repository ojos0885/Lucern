"""Headless 3-dimension mistake triage & chapter-tree mistakes index (Batch W3)."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import sqlite3
import time
from typing import Any
import uuid

from deeptutor.services.cognition.identity import scope_keys
from deeptutor.services.practice.taxonomy import (
    _get_atlas_lookup,
    resolve_entry_taxonomy_in_conn,
)
from deeptutor.services.storage.store_registry import record_store_version
from deeptutor.services.wiki.anchors import (
    clamp_fallback_quote,
    create_or_get_anchor,
    normalize_workspace_wire_id,
)
from deeptutor.services.wiki.compiler import compile_page_deterministic
from deeptutor.services.wiki.paths import ALLOWED_SUBJECT_IDS, WikiPathError, validate_page_key
from deeptutor.services.wiki.schema import ensure_wiki_schema

MISTAKE_TRIAGE_FEATURE = "mistake_triage_v1"
MISTAKE_TRIAGE_VERSION = 1

VALID_REASON_DIMS: frozenset[str] = frozenset(
    {
        "formula_theorem_gap",
        "reasoning_derail_step_k",
        "calculation_slip",
    }
)

_REQUIRED_INDEXES: tuple[str, ...] = (
    "idx_mistake_triage_entry_scope",
    "idx_mistake_triage_kc_dim",
    "idx_mistake_triage_material_chapter",
)

_DDL_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS mistake_triage_tags (
        tag_id          TEXT PRIMARY KEY,
        user_id         TEXT NOT NULL DEFAULT 'local',
        workspace_id    TEXT NOT NULL DEFAULT 'default',
        entry_id        INTEGER NOT NULL,
        artifact_id     TEXT NOT NULL DEFAULT '',
        kc_id           TEXT NOT NULL DEFAULT '',
        material_id     TEXT NOT NULL DEFAULT '',
        chapter_key     TEXT NOT NULL DEFAULT '',
        reason_dim      TEXT NOT NULL CHECK (reason_dim IN (
                            'formula_theorem_gap',
                            'reasoning_derail_step_k',
                            'calculation_slip'
                        )),
        derail_step_k   INTEGER CHECK (derail_step_k IS NULL OR derail_step_k >= 1),
        note_short      TEXT NOT NULL DEFAULT '' CHECK (length(note_short) <= 240),
        anchor_id       TEXT NOT NULL DEFAULT '',
        wiki_synced_at  REAL,
        created_at      REAL NOT NULL,
        updated_at      REAL NOT NULL
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_mistake_triage_entry_scope
        ON mistake_triage_tags(user_id, workspace_id, entry_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_mistake_triage_kc_dim
        ON mistake_triage_tags(user_id, workspace_id, kc_id, reason_dim)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_mistake_triage_material_chapter
        ON mistake_triage_tags(user_id, workspace_id, material_id, chapter_key)
    """,
)


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _index_exists(conn: sqlite3.Connection, index_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='index' AND name=?",
        (index_name,),
    ).fetchone()
    return row is not None


def ensure_mistake_triage_schema(conn: sqlite3.Connection) -> None:
    """Idempotently create ``mistake_triage_tags`` & indexes and register ``mistake_triage_v1``."""
    try:
        if _table_exists(conn, "lucern_store_versions"):
            ver_row = conn.execute(
                "SELECT version FROM lucern_store_versions WHERE feature = ?",
                (MISTAKE_TRIAGE_FEATURE,),
            ).fetchone()
            if (
                ver_row is not None
                and int(ver_row[0]) >= MISTAKE_TRIAGE_VERSION
                and _table_exists(conn, "mistake_triage_tags")
                and all(_index_exists(conn, idx) for idx in _REQUIRED_INDEXES)
            ):
                return
    except sqlite3.OperationalError:
        pass

    for stmt in _DDL_STATEMENTS:
        conn.execute(stmt)
    record_store_version(conn, MISTAKE_TRIAGE_FEATURE, MISTAKE_TRIAGE_VERSION)


@lru_cache(maxsize=1)
def _subject_label_map() -> dict[str, str]:
    labels: dict[str, str] = {}
    try:
        from deeptutor.learning.atlas.loader import _SUBJECT_META_DEFAULTS

        for sid, meta in _SUBJECT_META_DEFAULTS.items():
            labels[sid] = str(meta.get("name_zh") or meta.get("name_en") or sid)
    except Exception:
        pass
    try:
        from deeptutor.learning.atlas.offline_tutor_store import list_international_courses

        for course in list_international_courses():
            cid = str(course.get("course_id") or "").strip()
            if cid:
                labels[cid] = str(course.get("course_zh") or course.get("course_en") or cid)
    except Exception:
        pass
    return labels


def _resolve_entry_material_id(row_dict: dict[str, Any]) -> str:
    mid = str(row_dict.get("material_id") or "").strip()
    if mid:
        return mid
    origin_type = str(row_dict.get("origin_type") or "").strip().lower()
    if origin_type in {"reading", "material", "immersive_reading"}:
        return str(row_dict.get("origin_ref") or "").strip()
    return ""


def _resolve_kc_wiki_page_key(kc_id: str) -> str:
    clean_kc = str(kc_id or "").strip()
    if "." not in clean_kc:
        return ""
    sid = clean_kc.split(".", 1)[0].strip()
    if sid not in ALLOWED_SUBJECT_IDS:
        return ""
    candidate = f"subjects/{sid}/{clean_kc}"
    try:
        validate_page_key(candidate)
        return candidate
    except WikiPathError:
        return ""


def _resolve_kc_display_label(
    kc_id: str,
    *,
    cog_names: dict[str, str],
    kc_by_id: dict[str, Any],
    fallback: str = "",
) -> str:
    clean_kc = str(kc_id or "").strip()
    if not clean_kc:
        return str(fallback or "").strip()
    if clean_kc in cog_names and cog_names[clean_kc]:
        return cog_names[clean_kc]
    akc = kc_by_id.get(clean_kc.casefold())
    if akc is not None:
        name_zh = str(getattr(akc, "name_zh", "") or "").strip()
        if name_zh:
            return name_zh
    if clean_kc.startswith("intl_"):
        try:
            from deeptutor.learning.atlas.offline_tutor_store import get_international_whiteboard

            intl = get_international_whiteboard(clean_kc)
            if intl is not None:
                return str(intl.get("kc_zh") or intl.get("kc_en") or clean_kc)
        except Exception:
            pass
    return str(fallback or clean_kc).strip()


def upsert_mistake_triage_tag(
    conn: sqlite3.Connection,
    *,
    entry_id: int,
    reason_dim: str,
    derail_step_k: int | None = None,
    note_short: str = "",
    artifact_id: str = "",
    chapter_key: str = "",
    anchor_id: str = "",
    user_id: str | None = None,
    workspace_id: str | None = None,
    wiki_root: Path | None = None,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
) -> dict[str, Any]:
    """Upsert a 3-dim mistake triage tag, compile Track A wiki pages, and enqueue outbox."""
    clean_dim = str(reason_dim or "").strip()
    if clean_dim not in VALID_REASON_DIMS:
        raise ValueError(f"Invalid reason_dim: {reason_dim!r}")

    clean_step_k: int | None = None
    if derail_step_k is not None:
        clean_step_k = int(derail_step_k)
        if clean_step_k < 1:
            raise ValueError("derail_step_k must be >= 1")

    clean_note = str(note_short or "").strip()
    if len(clean_note) > 240:
        raise ValueError("note_short must be <= 240 characters")

    clean_artifact_id = str(artifact_id or "").strip()
    clean_anchor_id = str(anchor_id or "").strip()

    ensure_mistake_triage_schema(conn)
    uid, ws = scope_keys(user_id, workspace_id)

    prev_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        if not _table_exists(conn, "notebook_entries"):
            raise KeyError(f"Notebook entry {entry_id} not found")

        nb_cols = {
            str(r[1]) for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
        }
        sel_cols = [
            "id",
            "question" if "question" in nb_cols else "'' AS question",
            "knowledge_point_id" if "knowledge_point_id" in nb_cols else "'' AS knowledge_point_id",
            "material_id" if "material_id" in nb_cols else "'' AS material_id",
            "section_id" if "section_id" in nb_cols else "'' AS section_id",
            "section_title" if "section_title" in nb_cols else "'' AS section_title",
            "origin_type" if "origin_type" in nb_cols else "'' AS origin_type",
            "origin_ref" if "origin_ref" in nb_cols else "'' AS origin_ref",
        ]
        row = conn.execute(
            f"SELECT {', '.join(sel_cols)} FROM notebook_entries WHERE id = ?",  # nosec B608
            (int(entry_id),),
        ).fetchone()
        if row is None:
            raise KeyError(f"Notebook entry {entry_id} not found")

        row_dict = dict(row)
        material_id = _resolve_entry_material_id(row_dict)
        if (
            allowed_material_ids is not None
            and material_id
            and material_id not in allowed_material_ids
        ):
            raise PermissionError(
                "This reading material is not assigned to this learning account."
            )

        kc_id = str(row_dict.get("knowledge_point_id") or "").strip()
        section_id = str(row_dict.get("section_id") or "").strip()
        section_title = str(row_dict.get("section_title") or "").strip()
        resolved_chapter = (
            str(chapter_key or "").strip()
            or section_title
            or (f"p.{section_id}" if section_id.isdigit() else "unassigned")
        )

        if material_id and section_id.isdigit() and int(section_id) >= 1 and not clean_anchor_id:
            anchor = create_or_get_anchor(
                conn,
                user_id=uid,
                content_workspace_id=ws,
                material_id=material_id,
                page_1based=int(section_id),
                fallback_quote=clamp_fallback_quote(str(row_dict.get("question") or "")),
                source_kind="locator_only",
            )
            clean_anchor_id = str(anchor.get("anchor_id") or "")

        now = time.time()
        new_tag_id = f"mtag_{uuid.uuid4().hex[:16]}"
        conn.execute(
            """INSERT INTO mistake_triage_tags (
                   tag_id, user_id, workspace_id, entry_id, artifact_id,
                   kc_id, material_id, chapter_key, reason_dim, derail_step_k,
                   note_short, anchor_id, wiki_synced_at, created_at, updated_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)
               ON CONFLICT(user_id, workspace_id, entry_id) DO UPDATE SET
                   artifact_id = excluded.artifact_id,
                   kc_id = excluded.kc_id,
                   material_id = excluded.material_id,
                   chapter_key = excluded.chapter_key,
                   reason_dim = excluded.reason_dim,
                   derail_step_k = excluded.derail_step_k,
                   note_short = excluded.note_short,
                   anchor_id = CASE
                       WHEN excluded.anchor_id != '' THEN excluded.anchor_id
                       ELSE mistake_triage_tags.anchor_id
                   END,
                   updated_at = excluded.updated_at""",
            (
                new_tag_id,
                uid,
                ws,
                int(entry_id),
                clean_artifact_id,
                kc_id,
                material_id,
                resolved_chapter,
                clean_dim,
                clean_step_k,
                clean_note,
                clean_anchor_id,
                now,
                now,
            ),
        )
        saved = conn.execute(
            """SELECT tag_id, anchor_id FROM mistake_triage_tags
               WHERE user_id = ? AND workspace_id = ? AND entry_id = ?""",
            (uid, ws, int(entry_id)),
        ).fetchone()
        assert saved is not None
        final_tag_id = str(saved["tag_id"])
        final_anchor_id = str(saved["anchor_id"] or "")

        ensure_wiki_schema(conn)
        compiled_pages: list[str] = []
        kc_page_key = _resolve_kc_wiki_page_key(kc_id)
        if kc_page_key:
            compile_page_deterministic(
                conn,
                kc_page_key,
                user_id=uid,
                workspace_id=ws,
                wiki_root=wiki_root,
                trigger_kind="mistake_tagged",
                allowed_material_ids=allowed_material_ids,
            )
            compiled_pages.append(kc_page_key)

        compile_page_deterministic(
            conn,
            "errors/index",
            user_id=uid,
            workspace_id=ws,
            wiki_root=wiki_root,
            trigger_kind="mistake_tagged",
            allowed_material_ids=allowed_material_ids,
        )
        compiled_pages.append("errors/index")

        sync_ts = time.time()
        for pk in compiled_pages:
            conn.execute(
                """INSERT INTO wiki_compile_outbox (
                       job_id, user_id, workspace_id, page_key, mode, trigger_kind,
                       priority, status, attempts, last_error, created_at, updated_at
                   ) VALUES (?, ?, ?, ?, 'deterministic', 'mistake_tagged', 80, 'done', 1, '', ?, ?)""",
                (f"wjob_{uuid.uuid4().hex[:16]}", uid, ws, pk, sync_ts, sync_ts),
            )

        conn.execute(
            "UPDATE mistake_triage_tags SET wiki_synced_at = ? WHERE tag_id = ?",
            (sync_ts, final_tag_id),
        )

        return {
            "tag_id": final_tag_id,
            "entry_id": int(entry_id),
            "kc_id": kc_id,
            "material_id": material_id,
            "chapter_key": resolved_chapter,
            "reason_dim": clean_dim,
            "derail_step_k": clean_step_k,
            "note_short": clean_note,
            "anchor_id": final_anchor_id,
            "wiki_synced_at": sync_ts,
            "compiled_pages": compiled_pages,
            "mutates_verified_mastered": False,
            "mutates_fsrs": False,
        }
    finally:
        conn.row_factory = prev_rf


def list_mistakes_index(
    conn: sqlite3.Connection,
    *,
    subject_id: str = "",
    material_id: str = "",
    chapter_key: str = "",
    reason_dim: str = "",
    high_confidence_only: bool = False,
    limit: int = 100,
    user_id: str | None = None,
    workspace_id: str | None = None,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
) -> dict[str, Any]:
    """Return subject/material-chapter aggregated mistake archive with Fail-Closed ACL."""
    clean_sid_filter = str(subject_id or "").strip()
    clean_mid_filter = str(material_id or "").strip()
    clean_chap_filter = str(chapter_key or "").strip()
    clean_dim_filter = str(reason_dim or "").strip()
    if clean_dim_filter and clean_dim_filter not in VALID_REASON_DIMS:
        raise ValueError(f"Invalid reason_dim: {reason_dim!r}")
    clamped_limit = max(1, min(int(limit), 200))

    if (
        clean_mid_filter
        and allowed_material_ids is not None
        and clean_mid_filter not in allowed_material_ids
    ):
        raise PermissionError(
            "This reading material is not assigned to this learning account."
        )

    ensure_mistake_triage_schema(conn)
    uid, ws = scope_keys(user_id, workspace_id)

    empty_dims = {
        "formula_theorem_gap": 0,
        "reasoning_derail_step_k": 0,
        "calculation_slip": 0,
    }
    if not _table_exists(conn, "notebook_entries"):
        return {
            "total": 0,
            "untagged_count": 0,
            "dim_counts": empty_dims,
            "subjects": [],
            "materials": [],
            "items": [],
        }

    prev_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        nb_cols = {
            str(r[1]) for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
        }
        has_subject_col = "subject_id" in nb_cols
        has_anchors = _table_exists(conn, "pdf_precise_anchors")
        has_sessions = _table_exists(conn, "sessions")

        def _col(name: str, default_expr: str = "''") -> str:
            return f"n.{name}" if name in nb_cols else f"{default_expr} AS {name}"

        anchor_select = (
            """a.anchor_id AS a_anchor_id,
               a.content_workspace_id AS a_content_workspace_id,
               a.reading_collection_id AS a_reading_collection_id,
               a.material_id AS a_material_id,
               a.pdf_sha256 AS a_pdf_sha256,
               a.page_1based AS a_page_1based,
               a.bbox_x0 AS a_bbox_x0,
               a.bbox_y0 AS a_bbox_y0,
               a.bbox_x1 AS a_bbox_x1,
               a.bbox_y1 AS a_bbox_y1,
               a.bboxes_json AS a_bboxes_json,
               a.quote_hash AS a_quote_hash,
               a.fallback_quote AS a_fallback_quote,
               a.source_kind AS a_source_kind"""
            if has_anchors
            else """'' AS a_anchor_id,
               '' AS a_content_workspace_id,
               '' AS a_reading_collection_id,
               '' AS a_material_id,
               '' AS a_pdf_sha256,
               NULL AS a_page_1based,
               NULL AS a_bbox_x0,
               NULL AS a_bbox_y0,
               NULL AS a_bbox_x1,
               NULL AS a_bbox_y1,
               '[]' AS a_bboxes_json,
               '' AS a_quote_hash,
               '' AS a_fallback_quote,
               '' AS a_source_kind"""
        )
        anchor_join = (
            "LEFT JOIN pdf_precise_anchors a ON a.anchor_id = t.anchor_id"
            if has_anchors
            else ""
        )

        where_parts = ["n.is_correct = 0"]
        if "result" in nb_cols:
            where_parts.append(
                "COALESCE(NULLIF(n.result, ''), 'graded') NOT IN ('ungraded', 'voided', '')"
            )
        if has_sessions and "session_id" in nb_cols:
            where_parts.append(
                "NOT EXISTS (SELECT 1 FROM sessions s WHERE s.id = n.session_id AND s.deleted_at IS NOT NULL)"
            )

        rows = conn.execute(
            f"""SELECT n.id,
                       {_col('question')},
                       {_col('correct_answer')},
                       {_col('user_answer')},
                       {_col('explanation')},
                       {_col('knowledge_point_id')},
                       {_col('mastery_path_id')},
                       {_col('subject_id')},
                       {_col('module_id')},
                       {_col('material_id')},
                       {_col('material_title')},
                       {_col('section_id')},
                       {_col('section_title')},
                       {_col('origin_type')},
                       {_col('origin_ref')},
                       {_col('confidence', 'NULL')},
                       {_col('updated_at', '0.0')},
                       t.reason_dim AS t_reason_dim,
                       t.derail_step_k AS t_derail_step_k,
                       t.note_short AS t_note_short,
                       t.chapter_key AS t_chapter_key,
                       t.anchor_id AS t_anchor_id,
                       t.updated_at AS t_updated_at,
                       {anchor_select}
                FROM notebook_entries n
                LEFT JOIN mistake_triage_tags t
                  ON t.entry_id = n.id AND t.user_id = ? AND t.workspace_id = ?
                {anchor_join}
                WHERE {' AND '.join(where_parts)}
                ORDER BY COALESCE(t.updated_at, n.updated_at, 0) DESC, n.id DESC""",  # nosec B608
            (uid, ws),
        ).fetchall()

        cog_names: dict[str, str] = {}
        if _table_exists(conn, "cognitive_kcs"):
            for cr in conn.execute(
                """SELECT kc_id, display_name FROM cognitive_kcs
                   WHERE (user_id = ? OR origin_kind = 'bootstrap')
                     AND workspace_id = ? AND deleted_at IS NULL""",
                (uid, ws),
            ).fetchall():
                cid = str(cr["kc_id"] or "").strip()
                cname = str(cr["display_name"] or "").strip()
                if cid and cname:
                    cog_names[cid] = cname

        atlas_cache = _get_atlas_lookup()
        _, kc_by_id, _ = atlas_cache
        subject_labels = _subject_label_map()

        material_title_cache: dict[str, str] = {}
        try:
            from deeptutor.reading.store import ReadingStore

            rstore = ReadingStore()
            for mf in rstore.list_materials():
                if allowed_material_ids is not None and mf.material_id not in allowed_material_ids:
                    continue
                material_title_cache[mf.material_id] = str(
                    mf.title or mf.filename or mf.material_id
                )
        except Exception:
            pass

        authorized_items: list[dict[str, Any]] = []
        subject_counts: dict[str, int] = {}
        material_agg: dict[str, dict[str, Any]] = {}

        for r in rows:
            d = dict(r)
            row_mid = _resolve_entry_material_id(d)
            if allowed_material_ids is not None and row_mid and row_mid not in allowed_material_ids:
                continue

            row_kc = str(d.get("knowledge_point_id") or "").strip()
            row_sid = str(d.get("subject_id") or "").strip() if has_subject_col else ""
            if not row_sid and "." in row_kc:
                prefix = row_kc.split(".", 1)[0].strip().lower()
                if prefix in ALLOWED_SUBJECT_IDS:
                    row_sid = prefix
            if not row_sid:
                try:
                    _, derived_sid, _, _, _ = resolve_entry_taxonomy_in_conn(
                        conn,
                        d,
                        atlas_cache=atlas_cache,
                    )
                    if derived_sid:
                        row_sid = derived_sid
                except Exception:
                    row_sid = ""

            row_mat_title = str(d.get("material_title") or "").strip()
            if not row_mat_title and row_mid:
                row_mat_title = material_title_cache.get(row_mid, "")

            section_id = str(d.get("section_id") or "").strip()
            section_title = str(d.get("section_title") or "").strip()
            row_chapter = (
                str(d.get("t_chapter_key") or "").strip()
                or section_title
                or (f"p.{section_id}" if section_id.isdigit() else ("unassigned" if row_mid else ""))
            )

            a_page = d.get("a_page_1based")
            page_1based: int | None = None
            if a_page is not None and int(a_page) >= 1:
                page_1based = int(a_page)
            elif section_id.isdigit() and int(section_id) >= 1:
                page_1based = int(section_id)

            raw_anchor_id = str(d.get("a_anchor_id") or d.get("t_anchor_id") or "").strip()
            anchor_summary: dict[str, Any] | None = None
            if d.get("a_anchor_id"):
                bbox_norm = (
                    [
                        round(float(d["a_bbox_x0"]), 6),
                        round(float(d["a_bbox_y0"]), 6),
                        round(float(d["a_bbox_x1"]), 6),
                        round(float(d["a_bbox_y1"]), 6),
                    ]
                    if (
                        d.get("a_bbox_x0") is not None
                        and d.get("a_bbox_y0") is not None
                        and d.get("a_bbox_x1") is not None
                        and d.get("a_bbox_y1") is not None
                    )
                    else None
                )
                try:
                    raw_bboxes = json.loads(d.get("a_bboxes_json") or "[]")
                    bboxes = raw_bboxes if isinstance(raw_bboxes, list) else []
                except (TypeError, ValueError):
                    bboxes = []
                anchor_summary = {
                    "schema_version": 1,
                    "anchor_id": str(d["a_anchor_id"]),
                    "content_workspace_id": normalize_workspace_wire_id(
                        d.get("a_content_workspace_id")
                    ),
                    "reading_collection_id": str(d.get("a_reading_collection_id") or ""),
                    "material_id": str(d.get("a_material_id") or row_mid),
                    "sha256": str(d.get("a_pdf_sha256") or ""),
                    "page_1based": max(1, int(d.get("a_page_1based") or page_1based or 1)),
                    "bbox_norm": bbox_norm,
                    "bboxes": bboxes,
                    "quote_hash": str(d.get("a_quote_hash") or ""),
                    "fallback_quote": clamp_fallback_quote(d.get("a_fallback_quote") or ""),
                    "source_kind": str(d.get("a_source_kind") or "locator_only"),
                }
            elif row_mid and page_1based is not None:
                anchor_summary = {
                    "schema_version": 1,
                    "anchor_id": raw_anchor_id,
                    "content_workspace_id": normalize_workspace_wire_id(ws),
                    "reading_collection_id": "",
                    "material_id": row_mid,
                    "sha256": "",
                    "page_1based": page_1based,
                    "bbox_norm": None,
                    "bboxes": [],
                    "quote_hash": "",
                    "fallback_quote": clamp_fallback_quote(str(d.get("question") or "")),
                    "source_kind": "locator_only",
                }

            conf_raw = d.get("confidence")
            conf_val = float(conf_raw) if conf_raw is not None else None
            high_conf = bool(conf_val is not None and conf_val >= 0.75)

            raw_reason = str(d.get("t_reason_dim") or "").strip()
            raw_step_k = d.get("t_derail_step_k")
            step_k_val = int(raw_step_k) if raw_step_k is not None else None
            updated_at = float(d.get("t_updated_at") or d.get("updated_at") or 0.0)

            item = {
                "entry_id": int(d["id"]),
                "question": str(d.get("question") or ""),
                "correct_answer": str(d.get("correct_answer") or ""),
                "user_answer": str(d.get("user_answer") or ""),
                "explanation": str(d.get("explanation") or ""),
                "subject_id": row_sid,
                "kc_id": row_kc,
                "kc_label": _resolve_kc_display_label(
                    row_kc,
                    cog_names=cog_names,
                    kc_by_id=kc_by_id,
                    fallback=section_title or row_kc,
                ),
                "material_id": row_mid,
                "material_title": row_mat_title,
                "chapter_key": row_chapter,
                "page_1based": page_1based,
                "anchor_id": raw_anchor_id,
                "anchor": anchor_summary,
                "wiki_page_key": _resolve_kc_wiki_page_key(row_kc),
                "reason_dim": raw_reason,
                "derail_step_k": step_k_val,
                "note_short": str(d.get("t_note_short") or "").strip(),
                "confidence": conf_val,
                "high_confidence_blindspot": high_conf,
                "updated_at": updated_at,
            }
            authorized_items.append(item)

            if row_sid:
                subject_counts[row_sid] = subject_counts.get(row_sid, 0) + 1
            if row_mid:
                mb = material_agg.get(row_mid)
                if mb is None:
                    mb = {
                        "material_id": row_mid,
                        "material_title": row_mat_title or row_mid,
                        "count": 0,
                        "chapters": {},
                    }
                    material_agg[row_mid] = mb
                elif not mb["material_title"] and row_mat_title:
                    mb["material_title"] = row_mat_title
                mb["count"] += 1
                if row_chapter:
                    mb["chapters"][row_chapter] = mb["chapters"].get(row_chapter, 0) + 1

        subjects_out = [
            {
                "subject_id": sid,
                "label": subject_labels.get(
                    sid,
                    material_title_cache.get(sid[9:], sid) if sid.startswith("material:") else sid,
                ),
                "count": cnt,
            }
            for sid, cnt in sorted(subject_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ]
        materials_out = []
        for mid, mb in sorted(
            material_agg.items(), key=lambda kv: (-kv[1]["count"], kv[0])
        ):
            chapters_out = [
                {"chapter_key": ck, "count": c_cnt}
                for ck, c_cnt in sorted(
                    mb["chapters"].items(), key=lambda kv: (-kv[1], kv[0])
                )
            ]
            materials_out.append(
                {
                    "material_id": mid,
                    "material_title": mb["material_title"],
                    "count": mb["count"],
                    "chapters": chapters_out,
                }
            )

        scoped_items = [
            it
            for it in authorized_items
            if (not clean_sid_filter or it["subject_id"] == clean_sid_filter)
            and (not clean_mid_filter or it["material_id"] == clean_mid_filter)
            and (not clean_chap_filter or it["chapter_key"] == clean_chap_filter)
        ]

        dim_counts = dict(empty_dims)
        untagged_count = 0
        for it in scoped_items:
            rd = it["reason_dim"]
            if rd in dim_counts:
                dim_counts[rd] += 1
            else:
                untagged_count += 1

        filtered_items = [
            it
            for it in scoped_items
            if (not clean_dim_filter or it["reason_dim"] == clean_dim_filter)
            and (not high_confidence_only or it["high_confidence_blindspot"])
        ]

        return {
            "total": len(filtered_items),
            "untagged_count": untagged_count,
            "dim_counts": dim_counts,
            "subjects": subjects_out,
            "materials": materials_out,
            "items": filtered_items[:clamped_limit],
        }
    finally:
        conn.row_factory = prev_rf


__all__ = [
    "MISTAKE_TRIAGE_FEATURE",
    "MISTAKE_TRIAGE_VERSION",
    "VALID_REASON_DIMS",
    "ensure_mistake_triage_schema",
    "list_mistakes_index",
    "upsert_mistake_triage_tag",
]
