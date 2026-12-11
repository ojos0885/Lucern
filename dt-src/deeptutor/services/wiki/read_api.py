"""Strictly read-only cross-/boost facade exposed by Personal Wiki."""

from __future__ import annotations

from collections.abc import Sequence
import json
import sqlite3
from typing import Any

from deeptutor.services.cognition.identity import scope_keys
from deeptutor.services.wiki.paths import ALLOWED_SUBJECT_IDS


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def get_kc_wiki_brief(
    conn: sqlite3.Connection,
    user_id: str | None,
    workspace_id: str | None,
    kc_ids: Sequence[str],
) -> dict[str, dict[str, Any]]:
    """Read-only brief per KC for /boost ② (pitfall cards, lint counts, triage dim counts)."""
    uid, ws = scope_keys(user_id, workspace_id)
    has_lint = _table_exists(conn, "wiki_lint_findings")
    has_triage = _table_exists(conn, "mistake_triage_tags")

    out: dict[str, dict[str, Any]] = {}
    for raw_kc in kc_ids:
        kc_id = str(raw_kc or "").strip()
        if not kc_id:
            continue
        sid = kc_id.split(".", 1)[0] if "." in kc_id else ""
        page_key = f"subjects/{sid}/{kc_id}" if sid in ALLOWED_SUBJECT_IDS else ""

        open_lint_count = 0
        pitfall_card: dict[str, Any] | None = None
        if has_lint:
            rows = conn.execute(
                """SELECT rule_code, summary, payload_json
                   FROM wiki_lint_findings
                   WHERE user_id = ? AND workspace_id = ? AND atlas_kc_id = ? AND status = 'open'
                   ORDER BY updated_at DESC""",
                (uid, ws, kc_id),
            ).fetchall()
            open_lint_count = len(rows)
            for r in rows:
                if str(r[0]) == "fsrs_decay_pitfall" and pitfall_card is None:
                    try:
                        payload = json.loads(r[2] or "{}")
                    except (TypeError, ValueError):
                        payload = {}
                    pitfall_card = {
                        "summary": str(r[1] or ""),
                        "preview": str(payload.get("pitfall_card_preview") or r[1] or "")[:180],
                        "retrievability": payload.get("retrievability"),
                    }

        triage_dim_counts: dict[str, int] = {}
        if has_triage:
            t_rows = conn.execute(
                """SELECT reason_dim, COUNT(*) FROM mistake_triage_tags
                   WHERE user_id = ? AND workspace_id = ? AND kc_id = ?
                   GROUP BY reason_dim""",
                (uid, ws, kc_id),
            ).fetchall()
            triage_dim_counts = {str(r[0]): int(r[1]) for r in t_rows}

        out[kc_id] = {
            "open_lint_count": open_lint_count,
            "pitfall_card": pitfall_card,
            "triage_dim_counts": triage_dim_counts,
            "page_key": page_key,
        }
    return out


def get_chapter_mistake_density(
    conn: sqlite3.Connection,
    user_id: str | None,
    workspace_id: str | None,
    material_id: str,
) -> dict[str, Any]:
    """Read-only chapter mistake density for a reading material."""
    uid, ws = scope_keys(user_id, workspace_id)
    clean_mid = str(material_id or "").strip()
    by_chapter: dict[str, int] = {}

    if _table_exists(conn, "mistake_triage_tags"):
        rows = conn.execute(
            """SELECT COALESCE(NULLIF(chapter_key, ''), 'unassigned'), COUNT(*)
               FROM mistake_triage_tags
               WHERE user_id = ? AND workspace_id = ? AND material_id = ?
               GROUP BY 1""",
            (uid, ws, clean_mid),
        ).fetchall()
        for r in rows:
            by_chapter[str(r[0])] = int(r[1])
    elif _table_exists(conn, "notebook_entries"):
        rows = conn.execute(
            """SELECT COALESCE(NULLIF(section_title, ''), 'unassigned'), COUNT(*)
               FROM notebook_entries
               WHERE material_id = ? AND is_correct = 0
               GROUP BY 1""",
            (clean_mid,),
        ).fetchall()
        for r in rows:
            by_chapter[str(r[0])] = int(r[1])

    return {
        "material_id": clean_mid,
        "total_mistakes": sum(by_chapter.values()),
        "by_chapter": by_chapter,
    }


def get_wiki_summary_metrics(
    conn: sqlite3.Connection,
    user_id: str | None,
    workspace_id: str | None,
) -> dict[str, Any]:
    """Read-only summary metrics for Wrapped recap & diagnostics."""
    uid, ws = scope_keys(user_id, workspace_id)
    total_pages = 0
    compiled_pages = 0
    user_edited_pages = 0
    if _table_exists(conn, "wiki_pages"):
        r = conn.execute(
            """SELECT COUNT(*),
                      SUM(CASE WHEN compiled_rev > 0 THEN 1 ELSE 0 END),
                      SUM(CASE WHEN user_section_md != '' AND user_section_md NOT LIKE '## 我的费曼讲通笔记与自检边界%' THEN 1 ELSE 0 END)
               FROM wiki_pages WHERE user_id = ? AND workspace_id = ?""",
            (uid, ws),
        ).fetchone()
        if r:
            total_pages = int(r[0] or 0)
            compiled_pages = int(r[1] or 0)
            user_edited_pages = int(r[2] or 0)

    open_lint_count = 0
    resolved_lint_count = 0
    if _table_exists(conn, "wiki_lint_findings"):
        lr = conn.execute(
            """SELECT SUM(CASE WHEN status = 'open' THEN 1 ELSE 0 END),
                      SUM(CASE WHEN status = 'resolved' THEN 1 ELSE 0 END)
               FROM wiki_lint_findings WHERE user_id = ? AND workspace_id = ?""",
            (uid, ws),
        ).fetchone()
        if lr:
            open_lint_count = int(lr[0] or 0)
            resolved_lint_count = int(lr[1] or 0)

    ingest_count = 0
    if _table_exists(conn, "wiki_external_ingest_items"):
        ir = conn.execute(
            "SELECT COUNT(*) FROM wiki_external_ingest_items WHERE user_id = ? AND workspace_id = ?",
            (uid, ws),
        ).fetchone()
        ingest_count = int(ir[0] or 0) if ir else 0

    anchor_count = 0
    if _table_exists(conn, "pdf_precise_anchors"):
        ar = conn.execute(
            "SELECT COUNT(*) FROM pdf_precise_anchors WHERE user_id = ?",
            (uid,),
        ).fetchone()
        anchor_count = int(ar[0] or 0) if ar else 0

    return {
        "total_pages": total_pages,
        "compiled_pages": compiled_pages,
        "user_edited_pages": user_edited_pages,
        "open_lint_count": open_lint_count,
        "resolved_lint_count": resolved_lint_count,
        "ingest_count": ingest_count,
        "anchor_count": anchor_count,
    }


__all__ = [
    "get_chapter_mistake_density",
    "get_kc_wiki_brief",
    "get_wiki_summary_metrics",
]
