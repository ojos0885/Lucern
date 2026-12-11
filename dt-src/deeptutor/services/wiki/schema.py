"""Idempotent SQLite schema and connection helpers for the headless Personal Wiki engine."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
import sqlite3

from deeptutor.services.storage.sqlite_conn import open_sqlite
from deeptutor.services.storage.store_registry import record_store_version

WIKI_STORE_FEATURE = "personal_wiki"
WIKI_STORE_VERSION = 1

_DDL_STATEMENTS: tuple[str, ...] = (
    # 1. Wiki Canonical Pages Index
    """
    CREATE TABLE IF NOT EXISTS wiki_pages (
        page_key               TEXT NOT NULL,
        user_id                TEXT NOT NULL DEFAULT 'local',
        workspace_id           TEXT NOT NULL DEFAULT 'default',
        page_kind              TEXT NOT NULL CHECK (page_kind IN ('index','log','errors_index','subject_kc','book_root','book_section')),
        subject_id             TEXT NOT NULL DEFAULT '',
        atlas_kc_id            TEXT NOT NULL DEFAULT '',
        material_id            TEXT NOT NULL DEFAULT '',
        section_key            TEXT NOT NULL DEFAULT '',
        title                  TEXT NOT NULL,
        rel_path               TEXT NOT NULL,
        compiled_rev           INTEGER NOT NULL DEFAULT 0,
        compiled_hash          TEXT NOT NULL DEFAULT '',
        user_section_md        TEXT NOT NULL DEFAULT '',
        user_section_hash      TEXT NOT NULL DEFAULT '',
        aliases_json           TEXT NOT NULL DEFAULT '[]',
        tags_json              TEXT NOT NULL DEFAULT '[]',
        lint_status            TEXT NOT NULL DEFAULT 'clean'
                               CHECK (lint_status IN ('clean','needs_review','contradiction_warning','broken_link')),
        is_dirty               INTEGER NOT NULL DEFAULT 1 CHECK (is_dirty IN (0,1)),
        last_compiled_at       REAL,
        created_at             REAL NOT NULL,
        updated_at             REAL NOT NULL,
        PRIMARY KEY (user_id, workspace_id, page_key)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_wiki_pages_kc ON wiki_pages(user_id, workspace_id, atlas_kc_id) WHERE atlas_kc_id != ''",
    "CREATE INDEX IF NOT EXISTS idx_wiki_pages_material ON wiki_pages(user_id, workspace_id, material_id) WHERE material_id != ''",
    "CREATE INDEX IF NOT EXISTS idx_wiki_pages_dirty_lint ON wiki_pages(user_id, workspace_id, is_dirty, lint_status)",
    "CREATE INDEX IF NOT EXISTS idx_wiki_pages_subject ON wiki_pages(user_id, workspace_id, subject_id, updated_at DESC)",
    # 2. Wiki Page Revisions
    """
    CREATE TABLE IF NOT EXISTS wiki_page_revisions (
        revision_id            TEXT PRIMARY KEY,
        user_id                TEXT NOT NULL DEFAULT 'local',
        workspace_id           TEXT NOT NULL DEFAULT 'default',
        page_key               TEXT NOT NULL,
        base_compiled_rev      INTEGER NOT NULL DEFAULT 0,
        author_kind            TEXT NOT NULL CHECK (author_kind IN ('deterministic','llm_refine','user_edit','obsidian_import','rollback')),
        status                 TEXT NOT NULL CHECK (status IN ('applied','pending_review','rejected','superseded')),
        compiled_md            TEXT NOT NULL,
        user_section_md        TEXT NOT NULL DEFAULT '',
        diff_summary           TEXT NOT NULL DEFAULT '',
        model_id               TEXT NOT NULL DEFAULT '',
        safety_checked         INTEGER NOT NULL DEFAULT 1 CHECK (safety_checked IN (0,1)),
        created_at             REAL NOT NULL,
        decided_at             REAL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_wiki_revisions_page_time ON wiki_page_revisions(user_id, workspace_id, page_key, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_wiki_revisions_pending ON wiki_page_revisions(user_id, workspace_id, status) WHERE status = 'pending_review'",
    # 3. Dedicated Wiki Compile Outbox
    """
    CREATE TABLE IF NOT EXISTS wiki_compile_outbox (
        job_id                 TEXT PRIMARY KEY,
        user_id                TEXT NOT NULL DEFAULT 'local',
        workspace_id           TEXT NOT NULL DEFAULT 'default',
        page_key               TEXT NOT NULL,
        mode                   TEXT NOT NULL DEFAULT 'deterministic' CHECK (mode IN ('deterministic','llm_refine')),
        trigger_kind           TEXT NOT NULL CHECK (trigger_kind IN (
                                   'manual','mistake_tagged','outcome_saved','kc_link_bound',
                                   'external_ingest','fsrs_event','obsidian_pull','bridge_elevation'
                               )),
        priority               INTEGER NOT NULL DEFAULT 50,
        status                 TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','done','failed','skipped')),
        attempts               INTEGER NOT NULL DEFAULT 0,
        last_error             TEXT NOT NULL DEFAULT '',
        created_at             REAL NOT NULL,
        updated_at             REAL NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_wiki_outbox_queue ON wiki_compile_outbox(status, priority DESC, created_at ASC)",
    # 4. Memory Reverse Lint Findings
    """
    CREATE TABLE IF NOT EXISTS wiki_lint_findings (
        finding_id             TEXT PRIMARY KEY,
        user_id                TEXT NOT NULL DEFAULT 'local',
        workspace_id           TEXT NOT NULL DEFAULT 'default',
        page_key               TEXT NOT NULL,
        atlas_kc_id            TEXT NOT NULL DEFAULT '',
        rule_code              TEXT NOT NULL CHECK (rule_code IN (
                                   'fsrs_decay_pitfall','contradiction_detected',
                                   'cross_subject_elevation','orphan_or_broken_link'
                               )),
        severity               TEXT NOT NULL CHECK (severity IN ('info','warning','critical')),
        status                 TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','acknowledged','resolved','dismissed')),
        summary                TEXT NOT NULL,
        payload_json           TEXT NOT NULL DEFAULT '{}',
        dedup_key              TEXT NOT NULL,
        created_at             REAL NOT NULL,
        updated_at             REAL NOT NULL
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_wiki_lint_dedup ON wiki_lint_findings(user_id, workspace_id, dedup_key)",
    "CREATE INDEX IF NOT EXISTS idx_wiki_lint_open ON wiki_lint_findings(user_id, workspace_id, status, rule_code)",
    # 5. Obsidian Mirror 3-Way Sync State
    """
    CREATE TABLE IF NOT EXISTS wiki_obsidian_mirror_state (
        user_id                  TEXT NOT NULL DEFAULT 'local',
        workspace_id             TEXT NOT NULL DEFAULT 'default',
        vault_id                 TEXT NOT NULL,
        page_key                 TEXT NOT NULL,
        rel_vault_path           TEXT NOT NULL,
        last_exported_rev        INTEGER NOT NULL DEFAULT 0,
        last_exported_fence_hash TEXT NOT NULL DEFAULT '',
        last_exported_user_hash  TEXT NOT NULL DEFAULT '',
        last_vault_mtime_ns      INTEGER NOT NULL DEFAULT 0,
        conflict_status          TEXT NOT NULL DEFAULT 'clean'
                                 CHECK (conflict_status IN ('clean','conflict_pending','resolved')),
        conflict_file_rel        TEXT NOT NULL DEFAULT '',
        last_synced_at           REAL NOT NULL,
        PRIMARY KEY (user_id, workspace_id, vault_id, page_key)
    )
    """,
    # 6. External Ingest Pointer Table (Contract 4 unified enum)
    """
    CREATE TABLE IF NOT EXISTS wiki_external_ingest_items (
        ingest_id              TEXT PRIMARY KEY,
        user_id                TEXT NOT NULL DEFAULT 'local',
        workspace_id           TEXT NOT NULL DEFAULT 'default',
        source_kind            TEXT NOT NULL CHECK (source_kind IN (
                                   'ocr_formula','umi_ocr','lecture_asr','web_ai_relay',
                                   'notebook_clip','co_writer_import','manual_clip'
                               )),
        idempotency_key        TEXT NOT NULL,
        target_kc_id           TEXT NOT NULL DEFAULT '',
        material_id            TEXT NOT NULL DEFAULT '',
        anchor_id              TEXT NOT NULL DEFAULT '',
        title                  TEXT NOT NULL DEFAULT '',
        excerpt_markdown       TEXT NOT NULL,
        audio_timestamp_sec    REAL,
        unverified_external    INTEGER NOT NULL DEFAULT 1 CHECK (unverified_external IN (0,1)),
        injection_sanitized    INTEGER NOT NULL DEFAULT 1 CHECK (injection_sanitized IN (0,1)),
        metadata_json          TEXT NOT NULL DEFAULT '{}',
        created_at             REAL NOT NULL
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_wiki_ingest_idem ON wiki_external_ingest_items(user_id, workspace_id, source_kind, idempotency_key)",
    "CREATE INDEX IF NOT EXISTS idx_wiki_ingest_target ON wiki_external_ingest_items(user_id, workspace_id, target_kc_id, material_id, created_at DESC)",
    # 7. Site-Wide PdfPreciseAnchor Registry
    """
    CREATE TABLE IF NOT EXISTS pdf_precise_anchors (
        anchor_id              TEXT PRIMARY KEY,
        user_id                TEXT NOT NULL DEFAULT 'local',
        content_workspace_id   TEXT NOT NULL DEFAULT 'default',
        reading_collection_id  TEXT NOT NULL DEFAULT '',
        material_id            TEXT NOT NULL,
        pdf_sha256             TEXT NOT NULL DEFAULT '',
        page_1based            INTEGER NOT NULL CHECK (page_1based >= 1),
        bbox_x0                REAL CHECK (bbox_x0 IS NULL OR (bbox_x0 >= 0.0 AND bbox_x0 <= 1.0)),
        bbox_y0                REAL CHECK (bbox_y0 IS NULL OR (bbox_y0 >= 0.0 AND bbox_y0 <= 1.0)),
        bbox_x1                REAL CHECK (bbox_x1 IS NULL OR (bbox_x1 >= 0.0 AND bbox_x1 <= 1.0)),
        bbox_y1                REAL CHECK (bbox_y1 IS NULL OR (bbox_y1 >= 0.0 AND bbox_y1 <= 1.0)),
        bboxes_json            TEXT NOT NULL DEFAULT '[]',
        quote_hash             TEXT NOT NULL DEFAULT '',
        fallback_quote         TEXT NOT NULL DEFAULT '' CHECK (length(fallback_quote) <= 200),
        source_kind            TEXT NOT NULL DEFAULT 'mineru_middle'
                               CHECK (source_kind IN ('mineru_middle','pdf_text_layer','user_selection','locator_only')),
        created_at             REAL NOT NULL,
        updated_at             REAL NOT NULL,
        CHECK (
            (bbox_x0 IS NULL AND bbox_y0 IS NULL AND bbox_x1 IS NULL AND bbox_y1 IS NULL)
            OR (bbox_x0 IS NOT NULL AND bbox_y0 IS NOT NULL AND bbox_x1 IS NOT NULL AND bbox_y1 IS NOT NULL
                AND bbox_x1 > bbox_x0 AND bbox_y1 > bbox_y0)
        )
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_pdf_anchors_material_page ON pdf_precise_anchors(user_id, content_workspace_id, material_id, page_1based)",
    "CREATE INDEX IF NOT EXISTS idx_pdf_anchors_sha_quote ON pdf_precise_anchors(user_id, pdf_sha256, page_1based, quote_hash) WHERE pdf_sha256 != '' AND quote_hash != ''",
)


def ensure_wiki_schema(conn: sqlite3.Connection) -> None:
    """Idempotently create all 7 Personal Wiki tables & indexes and record store version 1."""
    try:
        ver_row = conn.execute(
            "SELECT version FROM lucern_store_versions WHERE feature = ?",
            (WIKI_STORE_FEATURE,),
        ).fetchone()
        if ver_row is not None and int(ver_row[0]) >= WIKI_STORE_VERSION:
            has_pages = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='wiki_pages'"
            ).fetchone()
            if has_pages is not None:
                has_subject_idx = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='index' AND name='idx_wiki_pages_subject'"
                ).fetchone()
                if has_subject_idx is None:
                    conn.execute(
                        "CREATE INDEX IF NOT EXISTS idx_wiki_pages_subject "
                        "ON wiki_pages(user_id, workspace_id, subject_id, updated_at DESC)"
                    )
                return
    except sqlite3.OperationalError:
        pass

    for stmt in _DDL_STATEMENTS:
        conn.execute(stmt)
    anchor_cols = {
        str(row[1]) for row in conn.execute("PRAGMA table_info(pdf_precise_anchors)").fetchall()
    }
    if "bboxes_json" not in anchor_cols:
        conn.execute(
            "ALTER TABLE pdf_precise_anchors ADD COLUMN bboxes_json TEXT NOT NULL DEFAULT '[]'"
        )
    record_store_version(conn, WIKI_STORE_FEATURE, WIKI_STORE_VERSION)


def default_wiki_db_path() -> Path:
    from deeptutor.services.path_service import get_path_service

    return get_path_service().get_chat_history_db()


@contextmanager
def open_wiki_db(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Open the wiki SQLite database via ``open_sqlite`` and ensure schema exists."""
    target = Path(db_path) if db_path is not None else default_wiki_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    with open_sqlite(target, timeout=15.0, row_factory=sqlite3.Row) as conn:
        ensure_wiki_schema(conn)
        yield conn


__all__ = [
    "WIKI_STORE_FEATURE",
    "WIKI_STORE_VERSION",
    "default_wiki_db_path",
    "ensure_wiki_schema",
    "open_wiki_db",
]
