"""Transactional single-workspace unify migrator, rollback & dry-run inspector (v1.1 Batch F1).

CLI:
    python -m deeptutor.services.workspace.unify_migrator --home <DEEPTUTOR_HOME>
        [--dry-run | --apply | --rollback <ts>] [--prune-orphan-outputs]
"""

from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
import time
from typing import Any, Callable, Iterable
import unicodedata
from urllib.parse import unquote
import uuid

from deeptutor.runtime.home import get_runtime_home
from deeptutor.runtime.runtime_lock import (
    _acquire_os_lock,
    _release_os_lock,
    is_desktop_runtime_locked,
    is_runtime_pid_alive,
    read_runtime_metadata,
)
from deeptutor.services.diagnostics.sqlite_preflight import SUPPORTED_STORE_VERSIONS
from deeptutor.services.storage.sqlite_conn import connect_sqlite, open_sqlite
from deeptutor.services.storage.store_registry import (
    NewerStoreSchemaError,
    read_database,
    record_store_version,
)
from deeptutor.utils.secret_files import ensure_private_directory

try:
    from deeptutor.services.storage.sqlite_conn import checkpoint_and_close_sqlite_pool
except ImportError:  # pragma: no cover - fallback until Track C pool helper lands
    def checkpoint_and_close_sqlite_pool(path_prefix: Path | str | None = None) -> int:
        return 0


logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# Canonical schema contracts (U-04, U-08, U-20, U-24)
# --------------------------------------------------------------------------- #

# All 25 tables in chat_history.db carrying a workspace identifier column and their
# canonical single-workspace default value: 7 '' + 1 '*' + 17 'default'.
CANONICAL_WS_DEFAULTS: dict[str, tuple[str, str]] = {
    # 7 empty-string tables
    "daily_activity_log": ("workspace_id", ""),
    "daily_quest_state": ("workspace_id", ""),
    "lecture_session_checkpoints": ("workspace_id", ""),
    "practice_attempt_artifacts": ("workspace_id", ""),
    "practice_feedback_events": ("workspace_id", ""),
    "study_rhythm_prefs": ("workspace_id", ""),
    "turn_submissions": ("workspace_id", ""),
    # 1 account-wide wildcard table
    "memory_claims_index": ("workspace_id", "*"),
    # 17 'default' tables
    "chem_lab_sessions": ("workspace_id", "default"),
    "cognitive_bitemporal_edges": ("workspace_id", "default"),
    "cognitive_evidence_log": ("workspace_id", "default"),
    "cognitive_kcs": ("workspace_id", "default"),
    "cognitive_projection_outbox": ("workspace_id", "default"),
    "kc_aliases": ("workspace_id", "default"),
    "kc_graph_edges": ("workspace_id", "default"),
    "kc_objective_links": ("workspace_id", "default"),
    "learner_kc_state": ("workspace_id", "default"),
    "pdf_precise_anchors": ("content_workspace_id", "default"),
    "wiki_compile_outbox": ("workspace_id", "default"),
    "wiki_external_ingest_items": ("workspace_id", "default"),
    "wiki_lint_findings": ("workspace_id", "default"),
    "wiki_obsidian_mirror_state": ("workspace_id", "default"),
    "wiki_page_revisions": ("workspace_id", "default"),
    "wiki_pages": ("workspace_id", "default"),
    "workspace_preferences": ("workspace_id", "default"),
}

# 13 scalar INTEGER columns referencing notebook_entries(id) without SQLite FK.
UNDECLARED_ENTRY_ID_REFS: dict[str, str] = {
    "assessment_attempts": "notebook_entry_id",
    "cognitive_evidence_log": "entry_id",
    "practice_attempt_artifacts": "entry_id",
    "practice_closed_book_retests": "entry_id",
    "practice_feedback_events": "entry_id",
    "practice_fsrs_remedy_items": "entry_id",
    "practice_micro_checks": "committed_entry_id",
    "practice_staged_cards": "committed_entry_id",
    "practice_step_diagnoses": "entry_id",
    "practice_transfer_challenges": "entry_id",
    "practice_verified_variants": "entry_id",
    "synergy_bitemporal_edges": "linked_entry_id",
    "synergy_stale_cards": "entry_id",
}

# 1 JSON integer-array column referencing notebook_entries(id).
UNDECLARED_ENTRY_ID_JSON_REFS: dict[str, str] = {
    "practice_chapter_checkpoints": "queued_entry_ids_json",
}

# Explicitly excluded TEXT column (NOT a notebook_entries.id).
UNDECLARED_EXCLUDED_ENTRY_ID_COLS: frozenset[tuple[str, str]] = frozenset(
    {("memory_claims_index", "entry_id")}
)

# 4 undeclared FK references to messages(id).
MESSAGE_ID_REFS: frozenset[tuple[str, str]] = frozenset(
    {
        ("messages", "parent_message_id"),
        ("turns", "assistant_message_id"),
        ("practice_turn_reference_solutions", "assistant_message_id"),
        ("sessions", "summary_up_to_msg_id"),
    }
)

# All 79 user tables + optional 80th table sync_card_tombstones.
CHAT_DB_KNOWN_TABLES: frozenset[str] = frozenset(
    {
        # S1 (4)
        "cognitive_kcs",
        "kc_graph_edges",
        "kc_aliases",
        "kc_objective_links",
        # S2 (9)
        "chem_lab_events",
        "cognitive_projection_outbox",
        "messages",
        "notebook_categories",
        "notebook_entries",
        "practice_hint_usage",
        "practice_implicit_credit_events",
        "synergy_outline_bilinks",
        "turn_events",
        # S3 (4)
        "practice_hint_state",
        "practice_mastery_mark",
        "practice_recall_drafts",
        "practice_review_state",
        # S4 (1)
        "practice_personalized_fsrs",
        # S5 (6)
        "daily_quest_state",
        "notebook_entry_categories",
        "practice_confirmation_prompts",
        "practice_hint",
        "reading_quiz_pending",
        "reading_quiz_rewards",
        # S6 (3)
        "practice_appeals",
        "practice_grade_tokens",
        "practice_review_events",
        # S7 (15)
        "practice_fsrs_remedy_batches",
        "practice_fsrs_remedy_items",
        "assessment_attempts",
        "cognitive_evidence_log",
        "practice_attempt_artifacts",
        "practice_chapter_checkpoints",
        "practice_closed_book_retests",
        "practice_feedback_events",
        "practice_micro_checks",
        "practice_staged_cards",
        "practice_step_diagnoses",
        "practice_transfer_challenges",
        "practice_verified_variants",
        "synergy_bitemporal_edges",
        "synergy_stale_cards",
        # S7b (1)
        "practice_turn_reference_solutions",
        # S8 (2)
        "learner_kc_state",
        "cognitive_bitemporal_edges",
        # S9 (3)
        "sessions",
        "turns",
        "turn_submissions",
        # S10 (25)
        "chem_lab_sessions",
        "chem_lab_snapshots",
        "daily_activity_log",
        "goal_graded_diagnostics",
        "goal_graded_node_overrides",
        "goal_graded_study_plans",
        "growth_keepsakes",
        "kc_aliases_legacy_v1",
        "kc_registry",
        "lecture_session_checkpoints",
        "memory_claims_index",
        "partner_bonds",
        "practice_blindspot_dismissals",
        "practice_boss_trials",
        "practice_distractor_misconceptions",
        "practice_drafts",
        "practice_imports",
        "practice_placement_sessions",
        "practice_reminder_prefs",
        "study_rhythm_prefs",
        "synergy_chapter_outcomes",
        "synergy_ecosystem_pool",
        "synergy_routing_ledger",
        "user_achievements",
        "workspace_preferences",
        # S11 (1)
        "lucern_store_versions",
        # S12 (7)
        "pdf_precise_anchors",
        "wiki_compile_outbox",
        "wiki_external_ingest_items",
        "wiki_lint_findings",
        "wiki_obsidian_mirror_state",
        "wiki_page_revisions",
        "wiki_pages",
        # Optional 80th table
        "sync_card_tombstones",
    }
)

MASTERY_DB_TABLES: tuple[str, ...] = (
    "mastery_paths",
    "mastery_events",
    "mastery_interactions",
    "mastery_learning_evidence",
    "mastery_path_leases",
    "mastery_path_sessions",
    "mastery_review_strategies",
    "mastery_schema_migrations",
    "mastery_topic_meta",
    "mastery_topic_sources",
    "reading_activities",
    "reading_progress",
)

DOC_HUB_CATALOG_TABLES: tuple[str, ...] = (
    "documents",
    "doc_aliases",
    "collection_documents",
    "ir_source_meta",
    "ir_assets",
    "ir_revisions",
    "ir_extent",
    "ir_units",
    "ir_chunks",
    "ir_block_frames",
    "ir_outline",
    "ir_outline_summaries",
    "pending_page_indexes",
)

VECTOR_META_TABLES: tuple[str, ...] = (
    "chunks",
    "extents",
    "files",
    "ivf_toc",
    "member_ranges",
    "members",
    "properties",
)

_DT_WS_QUERY_RE = re.compile(r"""([?&])dt_workspace=(ws_[0-9a-f]{32})(?=[&#"'\s)>\]\\]|$)""")
_WS_ITEM_PATH_RE = re.compile(r"/files/workspace-items/(ws_[0-9a-f]{32})/")
_ATT_URL_RE = re.compile(r"/files/attachments/([^/?#\s\"'<>]+)/([^/?#\s\"'<>]+)/([^/?#\s\"'<>]+)")
_WSI_URL_RE = re.compile(r"/files/workspace-items/(ws_[0-9a-f]{32})/(wsi_[0-9a-f]{32})")
_WS_ID_RE = re.compile(r"^ws_[0-9a-f]{32}$")
_SAFE_TS_RE = re.compile(r"^[A-Za-z0-9._-]+$")


class MigrationConflictError(RuntimeError):
    """Raised when an active writer or lock prevents safe migration (exit code 2)."""


class MigrationVerificationError(RuntimeError):
    """Raised when post-merge integrity or broken-link checks fail."""


@dataclass
class MergeReceipt:
    workspace_id: str
    subject_id: str = ""
    table_counts: dict[str, dict[str, int]] = field(default_factory=dict)
    collapsed_kcs: int = 0
    preserved_kcs: int = 0
    skipped_atlas_edges: int = 0
    fsrs_replayed_entries: int = 0
    rebuilt_kcs: int = 0
    wiki_conflicts: int = 0
    uri_rewrites: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# --------------------------------------------------------------------------- #
# Low-level helpers (strictly via store_registry / sqlite_conn, 0 bare connect)
# --------------------------------------------------------------------------- #


def _quote(ident: str) -> str:
    return '"' + ident.replace('"', '""') + '"'


def _normalize_label(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(text)).casefold().split())


def _is_linklike(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return bool(
        os.path.islink(path)
        or (getattr(info, "st_file_attributes", 0) & 0x400)
    )


def _assert_no_links(path: Path, *, check_parents: bool = False) -> Path:
    absolute = Path(os.path.abspath(path))
    targets = (absolute, *absolute.parents) if check_parents else (absolute,)
    for part in targets:
        if _is_linklike(part):
            raise MigrationVerificationError(
                f"Symbolic link/reparse point is not allowed: {part}"
            )
    return absolute


def _safe_rel_path(root: Path, rel: Path | str) -> Path:
    rel_path = Path(rel)
    if rel_path.is_absolute() or ".." in rel_path.parts:
        raise MigrationVerificationError(f"Path traversal rejected: {rel!r}")
    candidate = root / rel_path
    _assert_no_links(candidate)
    resolved_root = root.resolve()
    resolved_cand = candidate.resolve()
    if not resolved_cand.is_relative_to(resolved_root):
        raise MigrationVerificationError(
            f"Resolved path escapes root {resolved_root}: {resolved_cand}"
        )
    return resolved_cand


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _atomic_write_json(path: Path, payload: Any) -> None:
    ensure_private_directory(path.parent)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _read_only_conn(path: Path):
    """Open an existing SQLite DB strictly read-only with PRAGMA query_only=ON."""
    ctx = read_database(path, offline=False)

    class _RoGuard:
        def __init__(self) -> None:
            self._conn: sqlite3.Connection | None = None

        def __enter__(self) -> sqlite3.Connection:
            self._conn = ctx.__enter__()
            self._conn.execute("PRAGMA query_only=ON")
            return self._conn

        def __exit__(self, exc_type, exc, tb) -> None:
            return ctx.__exit__(exc_type, exc, tb)

    return _RoGuard()


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        is not None
    )


def _table_columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [str(r[1]) for r in conn.execute(f"PRAGMA table_info({_quote(table)})").fetchall()]


def _safe_move_dir(src: Path, dst: Path) -> None:
    _assert_no_links(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        raise MigrationVerificationError(f"Archive target already exists: {dst}")
    try:
        os.replace(src, dst)
        return
    except OSError:
        # Cross-volume fallback: copy, verify file count & sizes, then remove source.
        shutil.copytree(src, dst, symlinks=False, copy_function=shutil.copy2)
        src_files = sorted(
            p.relative_to(src).as_posix() for p in src.rglob("*") if p.is_file()
        )
        dst_files = sorted(
            p.relative_to(dst).as_posix() for p in dst.rglob("*") if p.is_file()
        )
        if src_files != dst_files:
            raise MigrationVerificationError(
                f"Cross-volume move verification failed for {src} -> {dst}"
            )
        shutil.rmtree(src)


def _copy_or_hardlink_file(
    src: Path,
    dst: Path,
    *,
    dedup_by_hash: dict[str, Path] | None = None,
    sha_hex: str | None = None,
) -> tuple[bool, int]:
    """Copy or hardlink `src` to `dst`. Returns (linked, bytes_saved)."""
    _assert_no_links(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    digest = sha_hex or _sha256_file(src)
    size = src.stat().st_size

    if dedup_by_hash is not None and digest in dedup_by_hash:
        canonical = dedup_by_hash[digest]
        if canonical.is_file() and canonical.resolve() != dst.resolve():
            try:
                if canonical.stat().st_dev == dst.parent.stat().st_dev:
                    if dst.exists():
                        dst.unlink()
                    os.link(canonical, dst)
                    return True, size
            except OSError:
                pass

    if not dst.exists():
        try:
            if src.stat().st_dev == dst.parent.stat().st_dev and dedup_by_hash is not None:
                os.link(src, dst)
                dedup_by_hash.setdefault(digest, dst)
                return True, size
        except OSError:
            pass
        fd, tmp_name = tempfile.mkstemp(dir=dst.parent, prefix=".copy-", suffix=".tmp")
        os.close(fd)
        tmp = Path(tmp_name)
        try:
            shutil.copyfile(src, tmp)
            os.replace(tmp, dst)
        finally:
            tmp.unlink(missing_ok=True)
    if dedup_by_hash is not None:
        dedup_by_hash.setdefault(digest, dst)
    return False, 0


def _snapshot_sqlite(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    with _read_only_conn(src) as src_conn, closing(connect_sqlite(dst, wal=False)) as dst_conn:
        src_conn.backup(dst_conn, pages=256)
        if dst_conn.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
            raise MigrationVerificationError(f"Failed to seal SQLite snapshot: {dst}")


def _remove_sqlite_sidecars(db_path: Path) -> None:
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = Path(str(db_path) + suffix)
        sidecar.unlink(missing_ok=True)


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for root_dir, _dirs, files in os.walk(path, followlinks=False):
        for fname in files:
            fp = Path(root_dir) / fname
            try:
                if not _is_linklike(fp):
                    total += fp.stat().st_size
            except OSError:
                pass
    return total


# --------------------------------------------------------------------------- #
# URI Rewriter & Broken Link Verifier (U-13, U-25)
# --------------------------------------------------------------------------- #


def build_uri_rewriter(
    merged_ws_ids: Iterable[str], general_ws_id: str
) -> Callable[[str], str]:
    merged_set = frozenset(str(w).strip() for w in merged_ws_ids if str(w).strip())
    gen_id = str(general_ws_id or "").strip()

    def _rewrite(text: str) -> str:
        if not text or not merged_set or "ws_" not in text:
            return text
        out = text
        if "dt_workspace=" in out:
            def _sub_query(m: re.Match[str]) -> str:
                if m.group(2) in merged_set:
                    return f"{m.group(1)}dt_workspace="
                return m.group(0)

            out = _DT_WS_QUERY_RE.sub(_sub_query, out)
        if "/files/workspace-items/" in out and gen_id:
            def _sub_wsi(m: re.Match[str]) -> str:
                if m.group(1) in merged_set:
                    return f"/files/workspace-items/{gen_id}/"
                return m.group(0)

            out = _WS_ITEM_PATH_RE.sub(_sub_wsi, out)
        return out

    return _rewrite


def _coerce_attachment_component(value: str) -> str:
    from deeptutor.utils.filenames import safe_filename

    base = os.path.basename(unquote(value or ""))
    return safe_filename(base) or "file"


def _verify_broken_links_in_db(
    conn: sqlite3.Connection,
    *,
    general_root: Path,
    default_user_dir: Path,
    merged_ws_ids: set[str],
    general_ws_id: str,
) -> list[dict[str, str]]:
    """Verify every /files/attachments/... and /files/workspace-items/... resolves on disk."""
    broken: list[dict[str, str]] = []
    att_root = general_root / "chat" / "attachments"
    legacy_att_root = default_user_dir / "workspace" / "chat" / "attachments"
    pres_root = default_user_dir / ".runtime" / "workspace_presentations"

    def _scan_text(table: str, pk_val: str, col: str, text: str) -> None:
        if not text:
            return
        if "/files/attachments/" in text:
            for sid_raw, aid_raw, fname_raw in _ATT_URL_RE.findall(text):
                sid = _coerce_attachment_component(sid_raw)
                aid = unquote(aid_raw)
                fname = _coerce_attachment_component(fname_raw)
                stored = f"{aid}_{fname}"
                ok = False
                for base in (att_root, legacy_att_root):
                    if not base.is_dir():
                        continue
                    candidate = base / sid / stored
                    try:
                        resolved = candidate.resolve()
                        if resolved.is_relative_to(base.resolve()) and resolved.is_file():
                            ok = True
                            break
                    except OSError:
                        continue
                if not ok:
                    broken.append(
                        {
                            "table": table,
                            "row": pk_val,
                            "column": col,
                            "url": f"/files/attachments/{sid_raw}/{aid_raw}/{fname_raw}",
                            "expected_name": f"{sid}/{stored}",
                        }
                    )
        if "/files/workspace-items/" in text:
            for ws_id, item_id in _WSI_URL_RE.findall(text):
                eff_ws = general_ws_id if ws_id in merged_ws_ids and general_ws_id else ws_id
                manifest_path = pres_root / eff_ws / "items" / f"{item_id}.json"
                ok = False
                if manifest_path.is_file():
                    try:
                        meta = json.loads(manifest_path.read_text(encoding="utf-8"))
                        sha = str(meta.get("sha256") or "")
                        blob = pres_root / eff_ws / "blobs" / sha
                        if sha and blob.is_file():
                            ok = True
                    except (OSError, ValueError):
                        ok = False
                if not ok:
                    broken.append(
                        {
                            "table": table,
                            "row": pk_val,
                            "column": col,
                            "url": f"/files/workspace-items/{ws_id}/{item_id}",
                            "expected_name": str(manifest_path),
                        }
                    )

    if _table_exists(conn, "messages"):
        cols = set(_table_columns(conn, "messages"))
        scan_cols = [c for c in ("content", "attachments_json", "events_json", "metadata_json") if c in cols]
        if scan_cols:
            sel = ", ".join(_quote(c) for c in scan_cols)
            for row in conn.execute(f"SELECT id, {sel} FROM messages"):  # nosec B608
                rid = str(row[0])
                for idx, cname in enumerate(scan_cols, start=1):
                    val = row[idx]
                    if isinstance(val, str) and "/files/" in val:
                        _scan_text("messages", rid, cname, val)
    if _table_exists(conn, "notebook_entries"):
        cols = set(_table_columns(conn, "notebook_entries"))
        scan_cols = [c for c in ("user_answer_images_json", "question", "explanation", "user_answer") if c in cols]
        if scan_cols:
            sel = ", ".join(_quote(c) for c in scan_cols)
            for row in conn.execute(f"SELECT id, {sel} FROM notebook_entries"):  # nosec B608
                rid = str(row[0])
                for idx, cname in enumerate(scan_cols, start=1):
                    val = row[idx]
                    if isinstance(val, str) and "/files/" in val:
                        _scan_text("notebook_entries", rid, cname, val)
    if _table_exists(conn, "practice_attempt_artifacts"):
        cols = set(_table_columns(conn, "practice_attempt_artifacts"))
        if "scratchpad_images_json" in cols:
            for rid, val in conn.execute(
                "SELECT artifact_id, scratchpad_images_json FROM practice_attempt_artifacts"
            ):
                if isinstance(val, str) and "/files/" in val:
                    _scan_text("practice_attempt_artifacts", str(rid), "scratchpad_images_json", val)
    return broken


# --------------------------------------------------------------------------- #
# Workspace Catalog Inspection & Active Writer Guard
# --------------------------------------------------------------------------- #


def _inspect_catalog(data_dir: Path) -> dict[str, Any]:
    catalog_path = data_dir / "user" / ".runtime" / "workspaces.sqlite3"
    merged_rows: list[dict[str, Any]] = []
    preserved_rows: list[dict[str, Any]] = []
    general_ws_id = ""
    has_migration_marker = False
    if not catalog_path.is_file():
        return {
            "exists": False,
            "merged": merged_rows,
            "preserved": preserved_rows,
            "general_workspace_id": general_ws_id,
            "has_migration_marker": False,
        }
    with _read_only_conn(catalog_path) as conn:
        if _table_exists(conn, "workspaces"):
            for row_id, payload_str in conn.execute(
                "SELECT id, payload FROM workspaces ORDER BY rowid"
            ):
                row = json.loads(payload_str)
                kind = str(row.get("kind") or "workspace")
                if kind == "workspace":
                    merged_rows.append(row)
                else:
                    preserved_rows.append(row)
                    if kind == "general" and not general_ws_id:
                        general_ws_id = str(row.get("workspace_id") or row_id)
        if _table_exists(conn, "metadata"):
            mig = conn.execute(
                "SELECT value FROM metadata WHERE key='migration'"
            ).fetchone()
            if mig and mig[0]:
                try:
                    has_migration_marker = bool(json.loads(mig[0]))
                except ValueError:
                    has_migration_marker = True
    if not general_ws_id:
        general_ws_id = f"ws_{uuid.uuid5(uuid.NAMESPACE_URL, 'local-admin:workspace:general').hex}"
    return {
        "exists": True,
        "merged": merged_rows,
        "preserved": preserved_rows,
        "general_workspace_id": general_ws_id,
        "has_migration_marker": has_migration_marker,
    }


@contextmanager
def _exclusive_migration_lock(lock_path: Path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_CREAT | os.O_RDWR
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    fd = os.open(str(lock_path), flags, 0o600)
    try:
        if os.fstat(fd).st_size == 0:
            os.write(fd, b"\0")
        try:
            _acquire_os_lock(fd)
        except OSError as exc:
            raise MigrationConflictError(
                f"Another unify migration is already in progress ({lock_path})."
            ) from exc
        try:
            yield
        finally:
            _release_os_lock(fd)
    finally:
        os.close(fd)


def _check_active_writers(home: Path, data_dir: Path, ws_rows: list[dict[str, Any]]) -> None:
    if is_desktop_runtime_locked(home):
        raise MigrationConflictError("Desktop runtime lock is held by an active backend.")
    meta = read_runtime_metadata(home)
    if is_runtime_pid_alive(meta):
        raise MigrationConflictError("Backend process is currently alive.")
    cat_info = _inspect_catalog(data_dir)
    if cat_info["has_migration_marker"]:
        raise MigrationConflictError("Workspace catalog has an active 'migration' marker.")

    db_candidates = [data_dir / "user" / "chat_history.db"]
    for row in ws_rows:
        ws_root = Path(str(row.get("path") or ""))
        db_candidates.append(ws_root / ".deeptutor" / "data" / "user" / "chat_history.db")
    for db_path in db_candidates:
        if not db_path.is_file():
            continue
        with _read_only_conn(db_path) as conn:
            if _table_exists(conn, "turns"):
                active = conn.execute(
                    "SELECT COUNT(*) FROM turns WHERE status IN ('queued','running','waiting_input')"
                ).fetchone()[0]
                if int(active or 0) > 0:
                    raise MigrationConflictError(
                        f"Active nonterminal turn(s) ({active}) found in {db_path}."
                    )


# --------------------------------------------------------------------------- #
# chat_history.db 79 + 1 Table Merge Engine
# --------------------------------------------------------------------------- #


def _bootstrap_chat_db_schema(
    dst_path: Path,
    *,
    src_path: Path | None = None,
) -> None:
    """Ensure `default` chat_history.db has complete 79+1 schema before merge transaction."""
    from deeptutor.services.cognition.preferences import _ensure as ensure_workspace_preferences
    from deeptutor.services.cognition.schema import ensure_cognition_schema
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.practice.sync_identity import ensure_tombstones
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    from deeptutor.services.wiki.schema import ensure_wiki_schema

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    SQLiteSessionStore(db_path=dst_path)

    src_has_tombstones = False
    missing_lazy_ddl: list[str] = []
    if src_path is not None and src_path.is_file():
        with _read_only_conn(src_path) as src_ro:
            src_tables = {
                str(r[0]): str(r[1])
                for r in src_ro.execute(
                    "SELECT name, sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL"
                ).fetchall()
            }
        src_has_tombstones = "sync_card_tombstones" in src_tables
    else:
        src_tables = {}

    with open_sqlite(dst_path, timeout=30.0) as conn:
        ensure_cognition_schema(conn)
        ensure_wiki_schema(conn)
        initialize_practice(conn)
        ensure_workspace_preferences(conn)
        existing_dst = {
            str(r[0])
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if src_has_tombstones or "sync_card_tombstones" in existing_dst:
            ensure_tombstones(conn)
        for tname, ddl in src_tables.items():
            if tname in CHAT_DB_KNOWN_TABLES and tname not in existing_dst:
                # Replicate lazy table schema if default never initialized that feature yet.
                safe_ddl = re.sub(
                    r"^\s*CREATE\s+TABLE\s+(?!IF\s+NOT\s+EXISTS\b)",
                    "CREATE TABLE IF NOT EXISTS ",
                    ddl,
                    count=1,
                    flags=re.IGNORECASE,
                )
                missing_lazy_ddl.append(safe_ddl)
        for ddl in missing_lazy_ddl:
            conn.execute(ddl)
        sess_cols = set(_table_columns(conn, "sessions"))
        if "subject_id" not in sess_cols:
            conn.execute("ALTER TABLE sessions ADD COLUMN subject_id TEXT NOT NULL DEFAULT ''")


def _merge_remedy_history(
    src: sqlite3.Connection,
    dst: sqlite3.Connection,
    id_map: dict[tuple[str, int], int],
    rewrite: Callable[[str], str],
    record: Callable[..., None],
) -> None:
    """Keep undo history attached to the same event after notebook id remapping.

    The batch is a parent, item ids and SQLite rowids are local counters.
    A stale or conflicting event must never gain an undo action in the target.
    """
    batches = "practice_fsrs_remedy_batches"
    items = "practice_fsrs_remedy_items"
    if not all(_table_exists(c, name) for c in (src, dst) for name in (batches, items)):
        return

    def insert_plan(table: str) -> tuple[list[str], str]:
        prefixes = {
            batches: "INSERT INTO practice_fsrs_remedy_batches (",
            items: "INSERT INTO practice_fsrs_remedy_items (",
        }
        prefix = prefixes[table]
        source = set(_table_columns(src, table))
        cols = [c for c in _table_columns(dst, table) if c != "id" and c in source]
        if "batch_id" not in cols:
            raise ValueError("Missing batch_id in remedy history")
        statement = "".join(
            (
                prefix,
                ", ".join(map(_quote, cols)),
                ") VALUES (",
                ", ".join("?" for _ in cols),
                ")",
            )
        )
        return cols, statement

    def entries(raw: Any) -> int | None:
        return id_map.get(("notebook_entries", raw)) if isinstance(raw, int) else None

    batch_cols, add_batch = insert_plan(batches)
    item_cols, add_item = insert_plan(items)
    seen: set[str] = set()
    nb = ni = skipped = duplicates = 0
    result = src.execute("SELECT * FROM practice_fsrs_remedy_batches")
    names = [col[0] for col in result.description]
    for raw in result:
        row = dict(zip(names, raw, strict=True))
        bid = row["batch_id"]
        nb += 1
        if dst.execute(
            "SELECT 1 FROM practice_fsrs_remedy_batches WHERE batch_id=?", (bid,)
        ).fetchone():
            continue
        if row.get("snapshot_meta_json"):
            meta = json.loads(row["snapshot_meta_json"])
            if isinstance(meta, dict) and isinstance(meta.get("affected_entry_ids"), list):
                meta["affected_entry_ids"] = [
                    mapped
                    for eid in meta["affected_entry_ids"]
                    if (mapped := entries(eid)) is not None
                ]
                row["snapshot_meta_json"] = json.dumps(meta, ensure_ascii=False)
        dst.execute(add_batch, [row[k] for k in batch_cols])
        seen.add(bid)
    record(batches, src_rows=nb, inserted=len(seen), deduped=nb - len(seen))

    result = src.execute("SELECT * FROM practice_fsrs_remedy_items ORDER BY id")
    names = [col[0] for col in result.description]
    for raw in result:
        row = dict(zip(names, raw, strict=True))
        ni += 1
        if row["batch_id"] not in seen:
            duplicates += 1
            continue
        eid = entries(row["entry_id"])
        if row["entry_id"] is not None and eid is None:
            skipped += 1
            continue
        row["entry_id"] = eid
        table, key, value = row["table_name"], row["row_key_col"], row["row_key"]
        target = None
        if table == "practice_review_events" and key in {"request_id", "rowid"}:
            if key == "rowid":
                source = src.execute(
                    "SELECT request_id FROM practice_review_events WHERE rowid=?",
                    (value,),
                ).fetchone()
                value = source[0] if source else None
                row["row_key_col"] = "request_id"
                row["row_key"] = value
            if value:
                target = dst.execute(
                    "SELECT entry_id FROM practice_review_events WHERE request_id=?",
                    (value,),
                ).fetchone()
        elif table == "cognitive_evidence_log" and key == "event_id":
            target = dst.execute(
                "SELECT entry_id FROM cognitive_evidence_log WHERE event_id=?",
                (value,),
            ).fetchone()
        if target is None or target[0] != eid:
            skipped += 1
            continue
        for key_name in ("prev_outcome_json", "new_outcome_json"):
            if isinstance(row.get(key_name), str):
                row[key_name] = rewrite(row[key_name])
        dst.execute(add_item, [row[k] for k in item_cols])
    record(
        items, src_rows=ni, inserted=ni - skipped - duplicates, deduped=duplicates, skipped=skipped
    )


def _snapshot_and_drop_triggers(
    conn: sqlite3.Connection, *, table: str = "notebook_entries"
) -> list[tuple[str, str]]:
    rows = conn.execute(
        "SELECT name, sql FROM sqlite_master WHERE type='trigger' AND tbl_name=? AND sql IS NOT NULL ORDER BY name",
        (table,),
    ).fetchall()
    saved = [(str(name), str(sql)) for name, sql in rows]
    for name, _ in saved:
        conn.execute(f"DROP TRIGGER IF EXISTS {_quote(name)}")
    return saved


def _recompute_fsrs_states_for_entries(
    conn: sqlite3.Connection, entry_ids: set[int], *, db_path: Path
) -> int:
    if not entry_ids:
        return 0
    from deeptutor.services.deterministic_sync import DeterministicSyncStore

    prev_factory = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        DeterministicSyncStore._recompute_fsrs_states_unlocked(
            conn, entry_ids, db_path=db_path
        )
    finally:
        conn.row_factory = prev_factory
    return len(entry_ids)


def _compute_claim_id(user_id: str, workspace: str, layer: str, doc_key: str, entry_id: str) -> str:
    return hashlib.sha256(
        json.dumps([user_id, workspace, layer, doc_key, entry_id], ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def _rewrite_value(
    val: Any, uri_rewriter: Callable[[str], str], receipt: MergeReceipt
) -> Any:
    if not isinstance(val, str) or not val:
        return val
    rewritten = uri_rewriter(val)
    if rewritten != val:
        receipt.uri_rewrites += 1
    return rewritten


def merge_chat_db(
    dst_path: Path,
    src_path: Path,
    ws_id: str,
    ws_subject_id: str = "",
    path_id_map: dict[str, str] | None = None,
    uri_rewriter: Callable[[str], str] | None = None,
) -> MergeReceipt:
    """Merge a single workspace's chat_history.db into default/chat_history.db transactionally."""
    receipt = MergeReceipt(workspace_id=ws_id, subject_id=ws_subject_id)
    if not src_path.is_file():
        return receipt

    p_map = path_id_map or {}
    rewriter = uri_rewriter or build_uri_rewriter([ws_id], "")

    _bootstrap_chat_db_schema(dst_path, src_path=src_path)

    with closing(connect_sqlite(dst_path, timeout=30.0)) as dst, _read_only_conn(src_path) as src:
        dst.execute("PRAGMA foreign_keys = ON")
        dst.execute("BEGIN IMMEDIATE")
        saved_triggers = _snapshot_and_drop_triggers(dst, table="notebook_entries")

        id_map: dict[tuple[str, int], int] = {}
        kc_map: dict[str, str] = {}
        claim_id_map: dict[str, str] = {}
        merged_entry_ids: set[int] = set()
        affected_kcs: set[tuple[str, str]] = set()
        msg_parent_patches: list[tuple[int, int]] = []
        turn_msg_patches: list[tuple[str, int]] = []
        session_msg_patches: list[tuple[str, int]] = []

        dst_table_cols: dict[str, list[str]] = {}
        src_table_cols: dict[str, list[str]] = {}

        def _common_cols(table: str) -> list[str]:
            if not _table_exists(src, table) or not _table_exists(dst, table):
                return []
            if table not in src_table_cols:
                src_table_cols[table] = _table_columns(src, table)
            if table not in dst_table_cols:
                dst_table_cols[table] = _table_columns(dst, table)
            dst_set = set(dst_table_cols[table])
            return [c for c in src_table_cols[table] if c in dst_set]

        def _record_count(table: str, *, src_rows: int = 0, inserted: int = 0, deduped: int = 0, skipped: int = 0) -> None:
            entry = receipt.table_counts.setdefault(
                table, {"src": 0, "inserted": 0, "deduped": 0, "skipped": 0}
            )
            entry["src"] += src_rows
            entry["inserted"] += inserted
            entry["deduped"] += deduped
            entry["skipped"] += skipped

        try:
            # --- Layer 0: lucern_store_versions (S11) ---
            if _table_exists(src, "lucern_store_versions"):
                rows = src.execute("SELECT feature, version FROM lucern_store_versions").fetchall()
                for feature, ver in rows:
                    feat = str(feature)
                    src_ver = int(ver)
                    max_supported = SUPPORTED_STORE_VERSIONS.get(feat, 1)
                    if src_ver > max_supported:
                        raise NewerStoreSchemaError(feat, src_ver, max_supported, src_path)
                    dst_row = dst.execute(
                        "SELECT version FROM lucern_store_versions WHERE feature=?", (feat,)
                    ).fetchone()
                    dst_ver = int(dst_row[0]) if dst_row else 0
                    record_store_version(dst, feat, max(src_ver, dst_ver))
                _record_count("lucern_store_versions", src_rows=len(rows), inserted=len(rows))

            # --- Collect evidence-referenced KCs before filtering S1 ---
            referenced_kcs: set[str] = set()
            if _table_exists(src, "cognitive_evidence_log"):
                for (kc_id,) in src.execute("SELECT DISTINCT kc_id FROM cognitive_evidence_log"):
                    if kc_id:
                        referenced_kcs.add(str(kc_id))
            if _table_exists(src, "cognitive_bitemporal_edges"):
                for (kc_id,) in src.execute(
                    "SELECT DISTINCT kc_id FROM cognitive_bitemporal_edges WHERE source_event_id IS NULL"
                ):
                    if kc_id:
                        referenced_kcs.add(str(kc_id))

            # Also include merge chain parents of referenced KCs.
            if _table_exists(src, "cognitive_kcs") and referenced_kcs:
                src_kc_parents = {
                    str(r[0]): str(r[1])
                    for r in src.execute(
                        "SELECT kc_id, merged_into_kc_id FROM cognitive_kcs WHERE merged_into_kc_id IS NOT NULL"
                    )
                }
                frontier = list(referenced_kcs)
                while frontier:
                    cur = frontier.pop()
                    parent = src_kc_parents.get(cur)
                    if parent and parent not in referenced_kcs:
                        referenced_kcs.add(parent)
                        frontier.append(parent)

            # Build dst bootstrap KC map by normalized display_name.
            dst_kc_ids: set[str] = set()
            dst_bootstrap_by_norm: dict[str, str] = {}
            if _table_exists(dst, "cognitive_kcs"):
                for kc_id, dname, origin in dst.execute(
                    "SELECT kc_id, display_name, origin_kind FROM cognitive_kcs WHERE deleted_at IS NULL"
                ):
                    k = str(kc_id)
                    dst_kc_ids.add(k)
                    if str(origin) == "bootstrap":
                        norm = _normalize_label(str(dname or ""))
                        if norm and norm not in dst_bootstrap_by_norm:
                            dst_bootstrap_by_norm[norm] = k
                for (kc_id,) in dst.execute("SELECT kc_id FROM cognitive_kcs WHERE deleted_at IS NOT NULL"):
                    dst_kc_ids.add(str(kc_id))

            # --- Layer 0: cognitive_kcs (S1 filter + kc_* collapse) ---
            collapsed_src_kcs: set[str] = set()
            cols = _common_cols("cognitive_kcs")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM cognitive_kcs").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                non_merge_cols = [c for c in cols if c != "merged_into_kc_id"]
                ins_sql = (
                    f"INSERT OR IGNORE INTO cognitive_kcs ({', '.join(_quote(c) for c in non_merge_cols)}) "
                    f"VALUES ({', '.join('?' for _ in non_merge_cols)})"
                )
                pending_merged_into: list[tuple[str, str]] = []
                inserted = deduped = skipped = 0
                for raw in rows:
                    vals = list(raw)
                    kc_id = str(vals[col_idx["kc_id"]])
                    origin = str(vals[col_idx["origin_kind"]]) if "origin_kind" in col_idx else ""
                    dname = str(vals[col_idx["display_name"]]) if "display_name" in col_idx else ""
                    norm = _normalize_label(dname)

                    if origin == "bootstrap":
                        if kc_id in dst_kc_ids:
                            kc_map[kc_id] = kc_id
                            skipped += 1
                            continue
                        if kc_id not in referenced_kcs:
                            if norm and norm in dst_bootstrap_by_norm:
                                kc_map[kc_id] = dst_bootstrap_by_norm[norm]
                            skipped += 1
                            continue
                    elif origin == "mastery_path" and kc_id.startswith("kc_"):
                        if kc_id not in referenced_kcs and norm and norm in dst_bootstrap_by_norm:
                            kc_map[kc_id] = dst_bootstrap_by_norm[norm]
                            collapsed_src_kcs.add(kc_id)
                            receipt.collapsed_kcs += 1
                            deduped += 1
                            continue

                    if "workspace_id" in col_idx:
                        vals[col_idx["workspace_id"]] = "default"
                    if "merged_into_kc_id" in col_idx and vals[col_idx["merged_into_kc_id"]]:
                        pending_merged_into.append((kc_id, str(vals[col_idx["merged_into_kc_id"]])))
                    insert_vals = [vals[col_idx[c]] for c in non_merge_cols]
                    cur = dst.execute(ins_sql, insert_vals)
                    dst_kc_ids.add(kc_id)
                    kc_map[kc_id] = kc_id
                    if cur.rowcount:
                        inserted += 1
                        if origin == "practice":
                            receipt.preserved_kcs += 1
                    else:
                        deduped += 1
                for kc_id, target_kc in pending_merged_into:
                    mapped_target = kc_map.get(target_kc, target_kc)
                    if mapped_target in dst_kc_ids:
                        dst.execute(
                            "UPDATE cognitive_kcs SET merged_into_kc_id = ? WHERE kc_id = ? AND merged_into_kc_id IS NULL",
                            (mapped_target, kc_id),
                        )
                _record_count("cognitive_kcs", src_rows=len(rows), inserted=inserted, deduped=deduped, skipped=skipped)

            # --- Layer 0: kc_registry ---
            cols = _common_cols("kc_registry")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM kc_registry").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT OR IGNORE INTO kc_registry ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                inserted = deduped = skipped = 0
                for raw in rows:
                    vals = list(raw)
                    k = str(vals[col_idx["kc_id"]])
                    if k in collapsed_src_kcs:
                        skipped += 1
                        continue
                    if "source_path_id" in col_idx and vals[col_idx["source_path_id"]]:
                        sp = str(vals[col_idx["source_path_id"]])
                        vals[col_idx["source_path_id"]] = p_map.get(sp, sp)
                    cur = dst.execute(ins_sql, vals)
                    inserted += int(cur.rowcount > 0)
                    deduped += int(cur.rowcount == 0)
                _record_count("kc_registry", src_rows=len(rows), inserted=inserted, deduped=deduped, skipped=skipped)

            # --- Layer 0: sessions ---
            dst_session_ids: set[str] = set()
            if _table_exists(dst, "sessions"):
                dst_session_ids = {str(r[0]) for r in dst.execute("SELECT id FROM sessions")}
            cols = _common_cols("sessions")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM sessions").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT OR IGNORE INTO sessions ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                inserted = deduped = 0
                for raw in rows:
                    vals = list(raw)
                    sid = str(vals[col_idx["id"]])
                    if "summary_up_to_msg_id" in col_idx:
                        old_sum = vals[col_idx["summary_up_to_msg_id"]]
                        if old_sum and int(old_sum) > 0:
                            session_msg_patches.append((sid, int(old_sum)))
                        vals[col_idx["summary_up_to_msg_id"]] = 0
                    if "subject_id" in col_idx:
                        existing_subj = str(vals[col_idx["subject_id"]] or "").strip()
                        if not existing_subj and ws_subject_id:
                            vals[col_idx["subject_id"]] = ws_subject_id
                    if "preferences_json" in col_idx and isinstance(vals[col_idx["preferences_json"]], str):
                        pref_raw = _rewrite_value(vals[col_idx["preferences_json"]], rewriter, receipt)
                        if p_map and pref_raw:
                            try:
                                pref_obj = json.loads(pref_raw)
                                if isinstance(pref_obj, dict):
                                    changed_pref = False
                                    for pkey in ("mastery_path_id", "path_id", "active_path_id"):
                                        pv = pref_obj.get(pkey)
                                        if isinstance(pv, str) and pv in p_map:
                                            pref_obj[pkey] = p_map[pv]
                                            changed_pref = True
                                    if changed_pref:
                                        pref_raw = json.dumps(pref_obj, ensure_ascii=False)
                            except ValueError:
                                pass
                        vals[col_idx["preferences_json"]] = pref_raw
                    cur = dst.execute(ins_sql, vals)
                    dst_session_ids.add(sid)
                    inserted += int(cur.rowcount > 0)
                    deduped += int(cur.rowcount == 0)
                _record_count("sessions", src_rows=len(rows), inserted=inserted, deduped=deduped)

            # --- Layer 0: chem_lab_sessions ---
            cols = _common_cols("chem_lab_sessions")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM chem_lab_sessions").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT OR IGNORE INTO chem_lab_sessions ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                inserted = deduped = 0
                for raw in rows:
                    vals = list(raw)
                    if "workspace_id" in col_idx:
                        vals[col_idx["workspace_id"]] = "default"
                    cur = dst.execute(ins_sql, vals)
                    inserted += int(cur.rowcount > 0)
                    deduped += int(cur.rowcount == 0)
                _record_count("chem_lab_sessions", src_rows=len(rows), inserted=inserted, deduped=deduped)

            # --- Layer 0: notebook_categories (dedup by name) ---
            cols = _common_cols("notebook_categories")
            if cols:
                non_pk_cols = [c for c in cols if c != "id"]
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM notebook_categories ORDER BY id ASC").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT INTO notebook_categories ({', '.join(_quote(c) for c in non_pk_cols)}) "
                    f"VALUES ({', '.join('?' for _ in non_pk_cols)})"
                )
                inserted = deduped = 0
                for raw in rows:
                    old_id = int(raw[col_idx["id"]])
                    cname = str(raw[col_idx["name"]])
                    existing = dst.execute(
                        "SELECT id FROM notebook_categories WHERE name = ?", (cname,)
                    ).fetchone()
                    if existing is not None:
                        id_map[("notebook_categories", old_id)] = int(existing[0])
                        deduped += 1
                    else:
                        cur = dst.execute(ins_sql, [raw[col_idx[c]] for c in non_pk_cols])
                        id_map[("notebook_categories", old_id)] = int(cur.lastrowid)
                        inserted += 1
                _record_count("notebook_categories", src_rows=len(rows), inserted=inserted, deduped=deduped)

            # --- Layer 0: goal_graded_study_plans ---
            cols = _common_cols("goal_graded_study_plans")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM goal_graded_study_plans").fetchall()  # nosec B608
                ins_sql = (
                    f"INSERT OR IGNORE INTO goal_graded_study_plans ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                inserted = 0
                for raw in rows:
                    cur = dst.execute(ins_sql, raw)
                    inserted += int(cur.rowcount > 0)
                _record_count("goal_graded_study_plans", src_rows=len(rows), inserted=inserted, deduped=len(rows) - inserted)

            # --- Layer 1: turns ---
            cols = _common_cols("turns")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM turns").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT OR IGNORE INTO turns ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                inserted = deduped = 0
                for raw in rows:
                    vals = list(raw)
                    tid = str(vals[col_idx["id"]])
                    if "assistant_message_id" in col_idx:
                        old_amid = vals[col_idx["assistant_message_id"]]
                        if old_amid is not None:
                            turn_msg_patches.append((tid, int(old_amid)))
                        vals[col_idx["assistant_message_id"]] = None
                    cur = dst.execute(ins_sql, vals)
                    inserted += int(cur.rowcount > 0)
                    deduped += int(cur.rowcount == 0)
                _record_count("turns", src_rows=len(rows), inserted=inserted, deduped=deduped)

            # --- Layer 1: messages ---
            cols = _common_cols("messages")
            if cols:
                non_pk_cols = [c for c in cols if c != "id"]
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM messages ORDER BY id ASC").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT INTO messages ({', '.join(_quote(c) for c in non_pk_cols)}) "
                    f"VALUES ({', '.join('?' for _ in non_pk_cols)})"
                )
                inserted = 0
                for raw in rows:
                    vals = list(raw)
                    old_id = int(vals[col_idx["id"]])
                    old_parent = (
                        vals[col_idx["parent_message_id"]]
                        if "parent_message_id" in col_idx
                        else None
                    )
                    if "parent_message_id" in col_idx:
                        vals[col_idx["parent_message_id"]] = None
                    for tcol in ("content", "events_json", "attachments_json", "metadata_json"):
                        if tcol in col_idx:
                            vals[col_idx[tcol]] = _rewrite_value(vals[col_idx[tcol]], rewriter, receipt)
                    cur = dst.execute(ins_sql, [vals[col_idx[c]] for c in non_pk_cols])
                    new_id = int(cur.lastrowid)
                    id_map[("messages", old_id)] = new_id
                    if old_parent is not None:
                        msg_parent_patches.append((new_id, int(old_parent)))
                    inserted += 1
                _record_count("messages", src_rows=len(rows), inserted=inserted)

            # --- Layer 1b: 2-phase messages(id) patches ---
            for new_msg_id, old_parent_id in msg_parent_patches:
                mapped_parent = id_map.get(("messages", old_parent_id))
                if mapped_parent is not None:
                    dst.execute(
                        "UPDATE messages SET parent_message_id = ? WHERE id = ?",
                        (mapped_parent, new_msg_id),
                    )
            for turn_id, old_amid in turn_msg_patches:
                mapped_amid = id_map.get(("messages", old_amid))
                if mapped_amid is not None:
                    taken = dst.execute(
                        "SELECT 1 FROM turns WHERE assistant_message_id = ?", (mapped_amid,)
                    ).fetchone()
                    if taken is None:
                        dst.execute(
                            "UPDATE turns SET assistant_message_id = ? WHERE id = ? AND assistant_message_id IS NULL",
                            (mapped_amid, turn_id),
                        )
            for sess_id, old_sum_id in session_msg_patches:
                mapped_sum = id_map.get(("messages", old_sum_id))
                if mapped_sum is not None:
                    dst.execute(
                        "UPDATE sessions SET summary_up_to_msg_id = ? WHERE id = ? AND (summary_up_to_msg_id IS NULL OR summary_up_to_msg_id = 0)",
                        (mapped_sum, sess_id),
                    )

            # --- Layer 1: chem_lab_events & chem_lab_snapshots ---
            cols = _common_cols("chem_lab_events")
            if cols:
                non_pk_cols = [c for c in cols if c != "id"]
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM chem_lab_events ORDER BY id ASC").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT OR IGNORE INTO chem_lab_events ({', '.join(_quote(c) for c in non_pk_cols)}) "
                    f"VALUES ({', '.join('?' for _ in non_pk_cols)})"
                )
                inserted = deduped = 0
                for raw in rows:
                    old_id = int(raw[col_idx["id"]])
                    cur = dst.execute(ins_sql, [raw[col_idx[c]] for c in non_pk_cols])
                    if cur.rowcount:
                        id_map[("chem_lab_events", old_id)] = int(cur.lastrowid)
                        inserted += 1
                    else:
                        deduped += 1
                _record_count("chem_lab_events", src_rows=len(rows), inserted=inserted, deduped=deduped)

            cols = _common_cols("chem_lab_snapshots")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM chem_lab_snapshots").fetchall()  # nosec B608
                ins_sql = (
                    f"INSERT OR IGNORE INTO chem_lab_snapshots ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                inserted = 0
                for raw in rows:
                    cur = dst.execute(ins_sql, raw)
                    inserted += int(cur.rowcount > 0)
                _record_count("chem_lab_snapshots", src_rows=len(rows), inserted=inserted, deduped=len(rows) - inserted)

            # --- Layer 1: notebook_entries (natural key dedup + PK strip) ---
            cols = _common_cols("notebook_entries")
            if cols:
                non_pk_cols = [c for c in cols if c != "id"]
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM notebook_entries ORDER BY id ASC").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT INTO notebook_entries ({', '.join(_quote(c) for c in non_pk_cols)}) "
                    f"VALUES ({', '.join('?' for _ in non_pk_cols)})"
                )
                inserted = deduped = 0
                for raw in rows:
                    vals = list(raw)
                    old_id = int(vals[col_idx["id"]])
                    if "session_id" in col_idx:
                        sid = vals[col_idx["session_id"]]
                        if not sid or str(sid) not in dst_session_ids:
                            vals[col_idx["session_id"]] = None
                    if "mastery_path_id" in col_idx and vals[col_idx["mastery_path_id"]]:
                        mp = str(vals[col_idx["mastery_path_id"]])
                        vals[col_idx["mastery_path_id"]] = p_map.get(mp, mp)
                    if "knowledge_point_id" in col_idx and vals[col_idx["knowledge_point_id"]]:
                        kp = str(vals[col_idx["knowledge_point_id"]])
                        vals[col_idx["knowledge_point_id"]] = kc_map.get(kp, kp)
                    if "subject_id" in col_idx:
                        existing_subj = str(vals[col_idx["subject_id"]] or "").strip()
                        if not existing_subj and ws_subject_id:
                            vals[col_idx["subject_id"]] = ws_subject_id
                    for tcol in (
                        "question",
                        "options_json",
                        "correct_answer",
                        "explanation",
                        "user_answer",
                        "user_answer_images_json",
                        "ai_judgment",
                    ):
                        if tcol in col_idx:
                            vals[col_idx[tcol]] = _rewrite_value(vals[col_idx[tcol]], rewriter, receipt)

                    origin_type = str(vals[col_idx["origin_type"]]) if "origin_type" in col_idx else "conversation"
                    origin_ref = str(vals[col_idx["origin_ref"]]) if "origin_ref" in col_idx else ""
                    turn_id = str(vals[col_idx["turn_id"]]) if "turn_id" in col_idx else ""
                    question_id = str(vals[col_idx["question_id"]]) if "question_id" in col_idx else ""

                    existing = dst.execute(
                        "SELECT id FROM notebook_entries WHERE origin_type=? AND origin_ref=? AND turn_id=? AND question_id=?",
                        (origin_type, origin_ref, turn_id, question_id),
                    ).fetchone()
                    if existing is not None:
                        eid = int(existing[0])
                        id_map[("notebook_entries", old_id)] = eid
                        merged_entry_ids.add(eid)
                        deduped += 1
                    else:
                        cur = dst.execute(ins_sql, [vals[col_idx[c]] for c in non_pk_cols])
                        id_map[("notebook_entries", old_id)] = int(cur.lastrowid)
                        inserted += 1
                _record_count("notebook_entries", src_rows=len(rows), inserted=inserted, deduped=deduped)

            # --- Layer 2: turn_events, turn_submissions ---
            cols = _common_cols("turn_events")
            if cols:
                non_pk_cols = [c for c in cols if c != "id"]
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM turn_events ORDER BY id ASC").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT OR IGNORE INTO turn_events ({', '.join(_quote(c) for c in non_pk_cols)}) "
                    f"VALUES ({', '.join('?' for _ in non_pk_cols)})"
                )
                inserted = deduped = 0
                for raw in rows:
                    vals = list(raw)
                    old_id = int(vals[col_idx["id"]])
                    for tcol in ("content", "metadata_json"):
                        if tcol in col_idx:
                            vals[col_idx[tcol]] = _rewrite_value(vals[col_idx[tcol]], rewriter, receipt)
                    cur = dst.execute(ins_sql, [vals[col_idx[c]] for c in non_pk_cols])
                    if cur.rowcount:
                        id_map[("turn_events", old_id)] = int(cur.lastrowid)
                        inserted += 1
                    else:
                        deduped += 1
                _record_count("turn_events", src_rows=len(rows), inserted=inserted, deduped=deduped)

            cols = _common_cols("turn_submissions")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM turn_submissions").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT OR IGNORE INTO turn_submissions ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                inserted = 0
                for raw in rows:
                    vals = list(raw)
                    if "workspace_id" in col_idx:
                        vals[col_idx["workspace_id"]] = ""
                    cur = dst.execute(ins_sql, vals)
                    inserted += int(cur.rowcount > 0)
                _record_count("turn_submissions", src_rows=len(rows), inserted=inserted, deduped=len(rows) - inserted)

            # --- Layer 2: notebook_entry_categories ---
            cols = _common_cols("notebook_entry_categories")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM notebook_entry_categories").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT OR IGNORE INTO notebook_entry_categories ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                inserted = deduped = skipped = 0
                for raw in rows:
                    vals = list(raw)
                    old_eid = int(vals[col_idx["entry_id"]])
                    old_cid = int(vals[col_idx["category_id"]])
                    new_eid = id_map.get(("notebook_entries", old_eid))
                    new_cid = id_map.get(("notebook_categories", old_cid))
                    if new_eid is None or new_cid is None:
                        skipped += 1
                        continue
                    vals[col_idx["entry_id"]] = new_eid
                    vals[col_idx["category_id"]] = new_cid
                    cur = dst.execute(ins_sql, vals)
                    inserted += int(cur.rowcount > 0)
                    deduped += int(cur.rowcount == 0)
                _record_count("notebook_entry_categories", src_rows=len(rows), inserted=inserted, deduped=deduped, skipped=skipped)

            # --- Layer 2: S3 1:1 entry_id INTEGER PK tables ---
            for tbl in (
                "practice_hint_state",
                "practice_mastery_mark",
                "practice_recall_drafts",
                "practice_review_state",
            ):
                cols = _common_cols(tbl)
                if not cols:
                    continue
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM {_quote(tbl)}").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_replace_sql = (
                    f"INSERT OR REPLACE INTO {_quote(tbl)} ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                ins_ignore_sql = (
                    f"INSERT OR IGNORE INTO {_quote(tbl)} ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                inserted = deduped = skipped = 0
                for raw in rows:
                    vals = list(raw)
                    old_eid = int(vals[col_idx["entry_id"]])
                    new_eid = id_map.get(("notebook_entries", old_eid))
                    if new_eid is None:
                        skipped += 1
                        continue
                    vals[col_idx["entry_id"]] = new_eid
                    if tbl == "practice_review_state" and new_eid in merged_entry_ids:
                        cur = dst.execute(ins_ignore_sql, vals)
                        deduped += 1
                    else:
                        cur = dst.execute(ins_replace_sql, vals)
                        inserted += int(cur.rowcount > 0)
                _record_count(tbl, src_rows=len(rows), inserted=inserted, deduped=deduped, skipped=skipped)

            # --- Layer 2: practice_hint, practice_confirmation_prompts ---
            for tbl in ("practice_hint", "practice_confirmation_prompts"):
                cols = _common_cols(tbl)
                if not cols:
                    continue
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM {_quote(tbl)}").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT OR IGNORE INTO {_quote(tbl)} ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                inserted = deduped = skipped = 0
                for raw in rows:
                    vals = list(raw)
                    new_eid = id_map.get(("notebook_entries", int(vals[col_idx["entry_id"]])))
                    if new_eid is None:
                        skipped += 1
                        continue
                    vals[col_idx["entry_id"]] = new_eid
                    cur = dst.execute(ins_sql, vals)
                    inserted += int(cur.rowcount > 0)
                    deduped += int(cur.rowcount == 0)
                _record_count(tbl, src_rows=len(rows), inserted=inserted, deduped=deduped, skipped=skipped)

            # --- Layer 2: practice_hint_usage & practice_implicit_credit_events (S2 AI PK) ---
            cols = _common_cols("practice_hint_usage")
            if cols:
                non_pk_cols = [c for c in cols if c != "id"]
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM practice_hint_usage ORDER BY id ASC").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT INTO practice_hint_usage ({', '.join(_quote(c) for c in non_pk_cols)}) "
                    f"VALUES ({', '.join('?' for _ in non_pk_cols)})"
                )
                inserted = skipped = 0
                for raw in rows:
                    vals = list(raw)
                    old_id = int(vals[col_idx["id"]])
                    new_eid = id_map.get(("notebook_entries", int(vals[col_idx["entry_id"]])))
                    if new_eid is None:
                        skipped += 1
                        continue
                    vals[col_idx["entry_id"]] = new_eid
                    cur = dst.execute(ins_sql, [vals[col_idx[c]] for c in non_pk_cols])
                    id_map[("practice_hint_usage", old_id)] = int(cur.lastrowid)
                    inserted += 1
                _record_count("practice_hint_usage", src_rows=len(rows), inserted=inserted, skipped=skipped)

            cols = _common_cols("practice_implicit_credit_events")
            if cols:
                non_pk_cols = [c for c in cols if c != "id"]
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM practice_implicit_credit_events ORDER BY id ASC").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT INTO practice_implicit_credit_events ({', '.join(_quote(c) for c in non_pk_cols)}) "
                    f"VALUES ({', '.join('?' for _ in non_pk_cols)})"
                )
                inserted = skipped = 0
                for raw in rows:
                    vals = list(raw)
                    old_id = int(vals[col_idx["id"]])
                    src_eid = id_map.get(("notebook_entries", int(vals[col_idx["source_entry_id"]])))
                    tgt_eid = id_map.get(("notebook_entries", int(vals[col_idx["target_entry_id"]])))
                    if src_eid is None or tgt_eid is None:
                        skipped += 1
                        continue
                    vals[col_idx["source_entry_id"]] = src_eid
                    vals[col_idx["target_entry_id"]] = tgt_eid
                    if "prereq_kp_id" in col_idx and vals[col_idx["prereq_kp_id"]]:
                        kp = str(vals[col_idx["prereq_kp_id"]])
                        vals[col_idx["prereq_kp_id"]] = kc_map.get(kp, kp)
                    cur = dst.execute(ins_sql, [vals[col_idx[c]] for c in non_pk_cols])
                    id_map[("practice_implicit_credit_events", old_id)] = int(cur.lastrowid)
                    inserted += 1
                _record_count("practice_implicit_credit_events", src_rows=len(rows), inserted=inserted, skipped=skipped)

            # --- Layer 2: S6 (practice_appeals, practice_grade_tokens, practice_review_events) ---
            for tbl in ("practice_appeals", "practice_grade_tokens"):
                cols = _common_cols(tbl)
                if not cols:
                    continue
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM {_quote(tbl)}").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT OR IGNORE INTO {_quote(tbl)} ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                inserted = deduped = skipped = 0
                for raw in rows:
                    vals = list(raw)
                    new_eid = id_map.get(("notebook_entries", int(vals[col_idx["entry_id"]])))
                    if new_eid is None:
                        skipped += 1
                        continue
                    vals[col_idx["entry_id"]] = new_eid
                    cur = dst.execute(ins_sql, vals)
                    inserted += int(cur.rowcount > 0)
                    deduped += int(cur.rowcount == 0)
                _record_count(tbl, src_rows=len(rows), inserted=inserted, deduped=deduped, skipped=skipped)

            cols = _common_cols("practice_review_events")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                order_cols = []
                if "reviewed_at" in cols:
                    order_cols.append("reviewed_at ASC")
                if "request_id" in cols:
                    order_cols.append("request_id ASC")
                order_sql = (" ORDER BY " + ", ".join(order_cols)) if order_cols else ""
                rows = src.execute(f"SELECT {sel} FROM practice_review_events{order_sql}").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                next_pre_seq = 1
                if "sync_seq" in col_idx:
                    next_pre_seq = int(
                        dst.execute(
                            "SELECT COALESCE(MAX(sync_seq), 0) FROM practice_review_events"
                        ).fetchone()[0]
                    ) + 1
                ins_sql = (
                    f"INSERT OR IGNORE INTO practice_review_events ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                inserted = deduped = skipped = 0
                for raw in rows:
                    vals = list(raw)
                    req_id = str(vals[col_idx["request_id"]])
                    if dst.execute(
                        "SELECT 1 FROM practice_review_events WHERE request_id = ?", (req_id,)
                    ).fetchone():
                        deduped += 1
                        continue
                    new_eid = id_map.get(("notebook_entries", int(vals[col_idx["entry_id"]])))
                    if new_eid is None:
                        skipped += 1
                        continue
                    vals[col_idx["entry_id"]] = new_eid
                    for tcol in ("answer", "outcome_json"):
                        if tcol in col_idx:
                            vals[col_idx[tcol]] = _rewrite_value(vals[col_idx[tcol]], rewriter, receipt)
                    if "sync_seq" in col_idx:
                        vals[col_idx["sync_seq"]] = next_pre_seq
                        next_pre_seq += 1
                    cur = dst.execute(ins_sql, vals)
                    if cur.rowcount:
                        inserted += 1
                        # Ensure FSRS-6 replays if a new event landed on an existing entry
                        if dst.execute(
                            "SELECT 1 FROM practice_review_state WHERE entry_id = ?", (new_eid,)
                        ).fetchone():
                            merged_entry_ids.add(new_eid)
                    else:
                        deduped += 1
                _record_count("practice_review_events", src_rows=len(rows), inserted=inserted, deduped=deduped, skipped=skipped)

            # --- Layer 2: S7 Undeclared entry_id refs (13 scalar + 1 JSON array) ---
            # First: cognitive_evidence_log (with sync_seq renumbering & kc/path/entry remap)
            cols = _common_cols("cognitive_evidence_log")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                order_cols = [c for c in ("observed_at", "recorded_at", "event_id") if c in cols]
                order_sql = (" ORDER BY " + ", ".join(f"{c} ASC" for c in order_cols)) if order_cols else ""
                rows = src.execute(f"SELECT {sel} FROM cognitive_evidence_log{order_sql}").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                next_cel_seq = int(
                    dst.execute(
                        "SELECT COALESCE(MAX(sync_seq), 0) FROM cognitive_evidence_log"
                    ).fetchone()[0]
                ) + 1
                ins_sql = (
                    f"INSERT INTO cognitive_evidence_log ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                inserted = deduped = 0
                for raw in rows:
                    vals = list(raw)
                    ev_id = str(vals[col_idx["event_id"]])
                    if dst.execute(
                        "SELECT 1 FROM cognitive_evidence_log WHERE event_id = ?", (ev_id,)
                    ).fetchone():
                        deduped += 1
                        continue
                    if "workspace_id" in col_idx:
                        vals[col_idx["workspace_id"]] = "default"
                    if "kc_id" in col_idx:
                        kc_raw = str(vals[col_idx["kc_id"]])
                        vals[col_idx["kc_id"]] = kc_map.get(kc_raw, kc_raw)
                    for pcol in ("path_id", "mastery_path_id"):
                        if pcol in col_idx and vals[col_idx[pcol]]:
                            pid = str(vals[col_idx[pcol]])
                            vals[col_idx[pcol]] = p_map.get(pid, pid)
                    if "entry_id" in col_idx and vals[col_idx["entry_id"]] is not None:
                        old_eid = int(vals[col_idx["entry_id"]])
                        if old_eid > 0 and ("notebook_entries", old_eid) in id_map:
                            vals[col_idx["entry_id"]] = id_map[("notebook_entries", old_eid)]
                    if "sync_seq" in col_idx:
                        vals[col_idx["sync_seq"]] = next_cel_seq
                        next_cel_seq += 1
                    dst.execute(ins_sql, vals)
                    uid = str(vals[col_idx["user_id"]]) if "user_id" in col_idx else "local"
                    affected_kcs.add((uid, str(vals[col_idx["kc_id"]])))
                    inserted += 1
                _record_count("cognitive_evidence_log", src_rows=len(rows), inserted=inserted, deduped=deduped)

            _merge_remedy_history(
                src,
                dst,
                id_map,
                lambda value: _rewrite_value(value, rewriter, receipt),
                _record_count,
            )

            # Remaining 11 scalar undeclared entry_id tables + 1 JSON array table
            s7_other_tables = [
                t for t in (*UNDECLARED_ENTRY_ID_REFS, *UNDECLARED_ENTRY_ID_JSON_REFS)
                if t not in {"cognitive_evidence_log", "practice_fsrs_remedy_items"}
            ]
            for tbl in s7_other_tables:
                cols = _common_cols(tbl)
                if not cols:
                    continue
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM {_quote(tbl)}").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT OR IGNORE INTO {_quote(tbl)} ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                ws_cfg = CANONICAL_WS_DEFAULTS.get(tbl)
                scalar_col = UNDECLARED_ENTRY_ID_REFS.get(tbl)
                json_col = UNDECLARED_ENTRY_ID_JSON_REFS.get(tbl)
                inserted = deduped = 0
                for raw in rows:
                    vals = list(raw)
                    if ws_cfg and ws_cfg[0] in col_idx:
                        vals[col_idx[ws_cfg[0]]] = ws_cfg[1]
                    if scalar_col and scalar_col in col_idx and vals[col_idx[scalar_col]] is not None:
                        old_eid = int(vals[col_idx[scalar_col]])
                        if old_eid > 0 and ("notebook_entries", old_eid) in id_map:
                            vals[col_idx[scalar_col]] = id_map[("notebook_entries", old_eid)]
                    if json_col and json_col in col_idx and isinstance(vals[col_idx[json_col]], str):
                        try:
                            arr = json.loads(vals[col_idx[json_col]] or "[]")
                            if isinstance(arr, list):
                                remapped_arr = [
                                    id_map.get(("notebook_entries", item), item)
                                    if isinstance(item, int) and not isinstance(item, bool)
                                    else item
                                    for item in arr
                                ]
                                vals[col_idx[json_col]] = json.dumps(remapped_arr, ensure_ascii=False)
                        except ValueError:
                            pass
                    for pcol in ("path_id", "mastery_path_id"):
                        if pcol in col_idx and vals[col_idx[pcol]]:
                            pid = str(vals[col_idx[pcol]])
                            vals[col_idx[pcol]] = p_map.get(pid, pid)
                    for kcol in ("kc_id", "knowledge_point_id"):
                        if kcol in col_idx and vals[col_idx[kcol]]:
                            kc_val = str(vals[col_idx[kcol]])
                            vals[col_idx[kcol]] = kc_map.get(kc_val, kc_val)
                    for tcol in ("scratchpad_images_json", "feedback_summary", "question", "explanation"):
                        if tcol in col_idx:
                            vals[col_idx[tcol]] = _rewrite_value(vals[col_idx[tcol]], rewriter, receipt)
                    cur = dst.execute(ins_sql, vals)
                    inserted += int(cur.rowcount > 0)
                    deduped += int(cur.rowcount == 0)
                _record_count(tbl, src_rows=len(rows), inserted=inserted, deduped=deduped)

            # --- Layer 2: S7b practice_turn_reference_solutions ---
            cols = _common_cols("practice_turn_reference_solutions")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM practice_turn_reference_solutions").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT OR IGNORE INTO practice_turn_reference_solutions ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                inserted = 0
                for raw in rows:
                    vals = list(raw)
                    if "assistant_message_id" in col_idx and vals[col_idx["assistant_message_id"]] is not None:
                        old_amid = int(vals[col_idx["assistant_message_id"]])
                        if ("messages", old_amid) in id_map:
                            vals[col_idx["assistant_message_id"]] = id_map[("messages", old_amid)]
                    cur = dst.execute(ins_sql, vals)
                    inserted += int(cur.rowcount > 0)
                _record_count("practice_turn_reference_solutions", src_rows=len(rows), inserted=inserted, deduped=len(rows) - inserted)

            # --- Layer 2: synergy_outline_bilinks (S2 AI PK + URI rewrite) ---
            cols = _common_cols("synergy_outline_bilinks")
            if cols:
                non_pk_cols = [c for c in cols if c != "link_id"]
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM synergy_outline_bilinks ORDER BY link_id ASC").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT INTO synergy_outline_bilinks ({', '.join(_quote(c) for c in non_pk_cols)}) "
                    f"VALUES ({', '.join('?' for _ in non_pk_cols)})"
                )
                inserted = 0
                for raw in rows:
                    vals = list(raw)
                    old_id = int(vals[col_idx["link_id"]])
                    for tcol in ("target_raw", "target_norm", "snippet", "source_id"):
                        if tcol in col_idx:
                            vals[col_idx[tcol]] = _rewrite_value(vals[col_idx[tcol]], rewriter, receipt)
                    cur = dst.execute(ins_sql, [vals[col_idx[c]] for c in non_pk_cols])
                    id_map[("synergy_outline_bilinks", old_id)] = int(cur.lastrowid)
                    inserted += 1
                _record_count("synergy_outline_bilinks", src_rows=len(rows), inserted=inserted)

            # --- Layer 2: optional 80th table sync_card_tombstones (MAX deleted_at + sync_seq) ---
            cols = _common_cols("sync_card_tombstones")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                order_sql = " ORDER BY deleted_at ASC, sync_key ASC" if "deleted_at" in cols else ""
                rows = src.execute(f"SELECT {sel} FROM sync_card_tombstones{order_sql}").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                next_tomb_seq = 1
                if "sync_seq" in col_idx:
                    next_tomb_seq = int(
                        dst.execute(
                            "SELECT COALESCE(MAX(sync_seq), 0) FROM sync_card_tombstones"
                        ).fetchone()[0]
                    ) + 1
                ins_sql = (
                    f"INSERT INTO sync_card_tombstones ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                inserted = deduped = 0
                for raw in rows:
                    vals = list(raw)
                    skey = str(vals[col_idx["sync_key"]])
                    src_del = float(vals[col_idx["deleted_at"]])
                    src_mat = str(vals[col_idx["material_id"]] or "") if "material_id" in col_idx else ""
                    existing = dst.execute(
                        "SELECT deleted_at FROM sync_card_tombstones WHERE sync_key = ?", (skey,)
                    ).fetchone()
                    if existing is not None:
                        if src_del > float(existing[0]):
                            if "sync_seq" in col_idx:
                                dst.execute(
                                    "UPDATE sync_card_tombstones SET deleted_at=?, material_id=?, sync_seq=? WHERE sync_key=?",
                                    (src_del, src_mat, next_tomb_seq, skey),
                                )
                                next_tomb_seq += 1
                            else:
                                dst.execute(
                                    "UPDATE sync_card_tombstones SET deleted_at=?, material_id=? WHERE sync_key=?",
                                    (src_del, src_mat, skey),
                                )
                        deduped += 1
                    else:
                        if "sync_seq" in col_idx:
                            vals[col_idx["sync_seq"]] = next_tomb_seq
                            next_tomb_seq += 1
                        dst.execute(ins_sql, vals)
                        inserted += 1
                _record_count("sync_card_tombstones", src_rows=len(rows), inserted=inserted, deduped=deduped)

            # --- Layer 3: memory_claims_index (preserve '*', recompute claim_id if ws changed) ---
            cols = _common_cols("memory_claims_index")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM memory_claims_index").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT INTO memory_claims_index ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)}) "
                    "ON CONFLICT(claim_id) DO UPDATE SET "
                    "raw_text_hash=excluded.raw_text_hash, kc_ids_json=excluded.kc_ids_json, "
                    "arbitration_status=excluded.arbitration_status, arbitration_note=excluded.arbitration_note, "
                    "evaluated_at=excluded.evaluated_at "
                    "WHERE excluded.evaluated_at > memory_claims_index.evaluated_at"
                )
                inserted = 0
                for raw in rows:
                    vals = list(raw)
                    old_cid = str(vals[col_idx["claim_id"]])
                    old_ws = str(vals[col_idx["workspace_id"]])
                    if old_ws != "*":
                        vals[col_idx["workspace_id"]] = "*"
                        new_cid = _compute_claim_id(
                            str(vals[col_idx["user_id"]]),
                            "*",
                            str(vals[col_idx["layer"]]),
                            str(vals[col_idx["doc_key"]]),
                            str(vals[col_idx["entry_id"]]),
                        )
                        vals[col_idx["claim_id"]] = new_cid
                        if new_cid != old_cid:
                            claim_id_map[old_cid] = new_cid
                    # Also remap kc_ids_json if any collapsed KC is inside
                    if "kc_ids_json" in col_idx and isinstance(vals[col_idx["kc_ids_json"]], str):
                        try:
                            kcs = json.loads(vals[col_idx["kc_ids_json"]] or "[]")
                            if isinstance(kcs, list):
                                vals[col_idx["kc_ids_json"]] = json.dumps(
                                    [kc_map.get(str(k), str(k)) for k in kcs]
                                )
                        except ValueError:
                            pass
                    dst.execute(ins_sql, vals)
                    inserted += 1
                _record_count("memory_claims_index", src_rows=len(rows), inserted=inserted)

            # --- Layer 3: cognitive_projection_outbox (cascade claim_id_map -> target_id) ---
            cols = _common_cols("cognitive_projection_outbox")
            if cols:
                non_pk_cols = [c for c in cols if c != "outbox_id"]
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM cognitive_projection_outbox ORDER BY outbox_id ASC").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT OR IGNORE INTO cognitive_projection_outbox ({', '.join(_quote(c) for c in non_pk_cols)}) "
                    f"VALUES ({', '.join('?' for _ in non_pk_cols)})"
                )
                inserted = deduped = 0
                for raw in rows:
                    vals = list(raw)
                    old_id = int(vals[col_idx["outbox_id"]])
                    if "workspace_id" in col_idx:
                        vals[col_idx["workspace_id"]] = "default"
                    if (
                        "target_store" in col_idx
                        and str(vals[col_idx["target_store"]]) == "memory_audit"
                        and "target_id" in col_idx
                    ):
                        tid = str(vals[col_idx["target_id"]])
                        if tid in claim_id_map:
                            vals[col_idx["target_id"]] = claim_id_map[tid]
                    cur = dst.execute(ins_sql, [vals[col_idx[c]] for c in non_pk_cols])
                    if cur.rowcount:
                        id_map[("cognitive_projection_outbox", old_id)] = int(cur.lastrowid)
                        inserted += 1
                    else:
                        deduped += 1
                _record_count("cognitive_projection_outbox", src_rows=len(rows), inserted=inserted, deduped=deduped)

            # --- Layer 3: cognitive_bitemporal_edges (ONLY source_event_id IS NULL) ---
            cols = _common_cols("cognitive_bitemporal_edges")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM cognitive_bitemporal_edges").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT OR IGNORE INTO cognitive_bitemporal_edges ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                pending_edge_links: list[tuple[str, str | None, str | None]] = []
                inserted = deduped = skipped = 0
                for raw in rows:
                    vals = list(raw)
                    if "source_event_id" in col_idx and vals[col_idx["source_event_id"]] is not None:
                        skipped += 1
                        continue
                    edge_id = str(vals[col_idx["edge_id"]])
                    if "workspace_id" in col_idx:
                        vals[col_idx["workspace_id"]] = "default"
                    if "kc_id" in col_idx:
                        kc_raw = str(vals[col_idx["kc_id"]])
                        vals[col_idx["kc_id"]] = kc_map.get(kc_raw, kc_raw)
                    sup_prev = (
                        str(vals[col_idx["supersedes_edge_id"]])
                        if "supersedes_edge_id" in col_idx and vals[col_idx["supersedes_edge_id"]]
                        else None
                    )
                    sup_next = (
                        str(vals[col_idx["superseded_by_edge_id"]])
                        if "superseded_by_edge_id" in col_idx and vals[col_idx["superseded_by_edge_id"]]
                        else None
                    )
                    if "supersedes_edge_id" in col_idx:
                        vals[col_idx["supersedes_edge_id"]] = None
                    if "superseded_by_edge_id" in col_idx:
                        vals[col_idx["superseded_by_edge_id"]] = None
                    cur = dst.execute(ins_sql, vals)
                    if sup_prev or sup_next:
                        pending_edge_links.append((edge_id, sup_prev, sup_next))
                    uid = str(vals[col_idx["user_id"]]) if "user_id" in col_idx else "local"
                    affected_kcs.add((uid, str(vals[col_idx["kc_id"]])))
                    inserted += int(cur.rowcount > 0)
                    deduped += int(cur.rowcount == 0)
                for edge_id, sup_prev, sup_next in pending_edge_links:
                    if sup_prev and dst.execute(
                        "SELECT 1 FROM cognitive_bitemporal_edges WHERE edge_id=?", (sup_prev,)
                    ).fetchone():
                        dst.execute(
                            "UPDATE cognitive_bitemporal_edges SET supersedes_edge_id=? WHERE edge_id=?",
                            (sup_prev, edge_id),
                        )
                    if sup_next and dst.execute(
                        "SELECT 1 FROM cognitive_bitemporal_edges WHERE edge_id=?", (sup_next,)
                    ).fetchone():
                        dst.execute(
                            "UPDATE cognitive_bitemporal_edges SET superseded_by_edge_id=? WHERE edge_id=?",
                            (sup_next, edge_id),
                        )
                _record_count("cognitive_bitemporal_edges", src_rows=len(rows), inserted=inserted, deduped=deduped, skipped=skipped)

            # Note: learner_kc_state is NEVER direct-copied (rebuilt in Layer 5).
            if _table_exists(src, "learner_kc_state"):
                lks_rows = src.execute("SELECT COUNT(*) FROM learner_kc_state").fetchone()[0]
                _record_count("learner_kc_state", src_rows=int(lks_rows), skipped=int(lks_rows))

            # --- Layer 3: kc_graph_edges, kc_aliases, kc_objective_links ---
            cols = _common_cols("kc_graph_edges")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM kc_graph_edges").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT OR IGNORE INTO kc_graph_edges ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                inserted = deduped = skipped = 0
                for raw in rows:
                    vals = list(raw)
                    sp = str(vals[col_idx["source_path_id"]] or "") if "source_path_id" in col_idx else ""
                    if sp in ("stem_atlas_v1", "stem_atlas_v2") or sp.startswith("stem_atlas"):
                        receipt.skipped_atlas_edges += 1
                        skipped += 1
                        continue
                    s_kc = str(vals[col_idx["src_kc_id"]])
                    d_kc = str(vals[col_idx["dst_kc_id"]])
                    if s_kc in collapsed_src_kcs or d_kc in collapsed_src_kcs:
                        skipped += 1
                        continue
                    m_s_kc = kc_map.get(s_kc, s_kc)
                    m_d_kc = kc_map.get(d_kc, d_kc)
                    if m_s_kc not in dst_kc_ids or m_d_kc not in dst_kc_ids:
                        skipped += 1
                        continue
                    vals[col_idx["src_kc_id"]] = m_s_kc
                    vals[col_idx["dst_kc_id"]] = m_d_kc
                    if "source_path_id" in col_idx and sp:
                        vals[col_idx["source_path_id"]] = p_map.get(sp, sp)
                    if "workspace_id" in col_idx:
                        vals[col_idx["workspace_id"]] = "default"
                    cur = dst.execute(ins_sql, vals)
                    inserted += int(cur.rowcount > 0)
                    deduped += int(cur.rowcount == 0)
                _record_count("kc_graph_edges", src_rows=len(rows), inserted=inserted, deduped=deduped, skipped=skipped)

            cols = _common_cols("kc_aliases")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM kc_aliases").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT OR IGNORE INTO kc_aliases ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                inserted = deduped = skipped = 0
                for raw in rows:
                    vals = list(raw)
                    akind = str(vals[col_idx["alias_kind"]]) if "alias_kind" in col_idx else ""
                    if akind == "legacy_kc_id":
                        skipped += 1
                        continue
                    old_kc = str(vals[col_idx["kc_id"]])
                    if old_kc in collapsed_src_kcs:
                        skipped += 1
                        continue
                    m_kc = kc_map.get(old_kc, old_kc)
                    if m_kc not in dst_kc_ids:
                        skipped += 1
                        continue
                    vals[col_idx["kc_id"]] = m_kc
                    if "workspace_id" in col_idx:
                        vals[col_idx["workspace_id"]] = "default"
                    cur = dst.execute(ins_sql, vals)
                    inserted += int(cur.rowcount > 0)
                    deduped += int(cur.rowcount == 0)
                _record_count("kc_aliases", src_rows=len(rows), inserted=inserted, deduped=deduped, skipped=skipped)

            cols = _common_cols("kc_objective_links")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM kc_objective_links").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT OR IGNORE INTO kc_objective_links ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                inserted = deduped = skipped = 0
                for raw in rows:
                    vals = list(raw)
                    old_kc = str(vals[col_idx["kc_id"]])
                    m_kc = kc_map.get(old_kc, old_kc)
                    if m_kc not in dst_kc_ids:
                        skipped += 1
                        continue
                    vals[col_idx["kc_id"]] = m_kc
                    for pcol in ("path_id", "mastery_path_id"):
                        if pcol in col_idx and vals[col_idx[pcol]]:
                            pid = str(vals[col_idx[pcol]])
                            vals[col_idx[pcol]] = p_map.get(pid, pid)
                    if "workspace_id" in col_idx:
                        vals[col_idx["workspace_id"]] = "default"
                    cur = dst.execute(ins_sql, vals)
                    inserted += int(cur.rowcount > 0)
                    deduped += int(cur.rowcount == 0)
                _record_count("kc_objective_links", src_rows=len(rows), inserted=inserted, deduped=deduped, skipped=skipped)

            # --- Layer 4: S4, S5 remaining, S10 remaining, S12 W1 ---
            # S4: practice_personalized_fsrs (singleton_id = 1)
            cols = _common_cols("practice_personalized_fsrs")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM practice_personalized_fsrs").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                upd_cols = [c for c in cols if c != "singleton_id"]
                ins_sql = (
                    f"INSERT INTO practice_personalized_fsrs ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)}) "
                    f"ON CONFLICT(singleton_id) DO UPDATE SET "
                    + ", ".join(f"{_quote(c)}=excluded.{_quote(c)}" for c in upd_cols)
                    + " WHERE (excluded.valid_reviews_at_fit > practice_personalized_fsrs.valid_reviews_at_fit) "
                    + "OR (excluded.valid_reviews_at_fit = practice_personalized_fsrs.valid_reviews_at_fit AND excluded.fitted_at > practice_personalized_fsrs.fitted_at)"
                )
                for raw in rows:
                    dst.execute(ins_sql, raw)
                _record_count("practice_personalized_fsrs", src_rows=len(rows), inserted=len(rows))

            # S5: daily_quest_state (workspace_id = '')
            cols = _common_cols("daily_quest_state")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM daily_quest_state").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT INTO daily_quest_state ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)}) "
                    "ON CONFLICT(owner_id, workspace_id, quest_date, slot) DO UPDATE SET "
                    "current_count = MAX(daily_quest_state.current_count, excluded.current_count), "
                    "rerolled_count = MAX(daily_quest_state.rerolled_count, excluded.rerolled_count), "
                    "completed_at = COALESCE(daily_quest_state.completed_at, excluded.completed_at)"
                )
                for raw in rows:
                    vals = list(raw)
                    if "workspace_id" in col_idx:
                        vals[col_idx["workspace_id"]] = ""
                    dst.execute(ins_sql, vals)
                _record_count("daily_quest_state", src_rows=len(rows), inserted=len(rows))

            # S10: daily_activity_log (workspace_id = '', sum numeric counters)
            cols = _common_cols("daily_activity_log")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM daily_activity_log").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                sum_cols = [c for c in ("xp_earned", "events_count", "in_window_bonus_xp", "in_window_hits") if c in col_idx]
                max_cols = [c for c in ("morning_hit", "evening_hit", "resonance_awarded", "daily_chest_claimed", "is_rest_day", "daily_seal_claimed") if c in col_idx]
                updates = [
                    *(f"{_quote(c)} = daily_activity_log.{_quote(c)} + excluded.{_quote(c)}" for c in sum_cols),
                    *(f"{_quote(c)} = MAX(daily_activity_log.{_quote(c)}, excluded.{_quote(c)})" for c in max_cols),
                ]
                if "weekly_chest_claimed_week" in col_idx:
                    updates.append(
                        "weekly_chest_claimed_week = COALESCE(NULLIF(daily_activity_log.weekly_chest_claimed_week, ''), excluded.weekly_chest_claimed_week)"
                    )
                conflict_clause = (
                    f"ON CONFLICT(owner_id, workspace_id, activity_date) DO UPDATE SET {', '.join(updates)}"
                    if updates
                    else "ON CONFLICT DO NOTHING"
                )
                ins_sql = (
                    f"INSERT INTO daily_activity_log ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)}) {conflict_clause}"
                )
                for raw in rows:
                    vals = list(raw)
                    if "workspace_id" in col_idx:
                        vals[col_idx["workspace_id"]] = ""
                    dst.execute(ins_sql, vals)
                _record_count("daily_activity_log", src_rows=len(rows), inserted=len(rows))

            # S12: wiki_pages (conflict -> higher compiled_rev wins, losing user_section_md -> wiki_page_revisions status='pending_review')
            cols = _common_cols("wiki_pages")
            if cols:
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM wiki_pages").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT INTO wiki_pages ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                upd_cols = [c for c in cols if c not in ("user_id", "workspace_id", "page_key")]
                upd_sql = (
                    f"UPDATE wiki_pages SET {', '.join(f'{_quote(c)}=?' for c in upd_cols)} "
                    "WHERE user_id=? AND workspace_id=? AND page_key=?"
                )
                inserted = deduped = 0
                for raw in rows:
                    vals = list(raw)
                    if "workspace_id" in col_idx:
                        vals[col_idx["workspace_id"]] = "default"
                    if "atlas_kc_id" in col_idx and vals[col_idx["atlas_kc_id"]]:
                        kc_v = str(vals[col_idx["atlas_kc_id"]])
                        vals[col_idx["atlas_kc_id"]] = kc_map.get(kc_v, kc_v)
                    uid = str(vals[col_idx["user_id"]])
                    pkey = str(vals[col_idx["page_key"]])
                    src_rev = int(vals[col_idx["compiled_rev"]]) if "compiled_rev" in col_idx else 0
                    src_upd = float(vals[col_idx["updated_at"]]) if "updated_at" in col_idx else 0.0
                    src_user_md = str(vals[col_idx["user_section_md"]] or "") if "user_section_md" in col_idx else ""

                    existing = dst.execute(
                        "SELECT compiled_rev, updated_at, user_section_md FROM wiki_pages WHERE user_id=? AND workspace_id='default' AND page_key=?",
                        (uid, pkey),
                    ).fetchone()
                    if existing is None:
                        dst.execute(ins_sql, vals)
                        inserted += 1
                    else:
                        dst_rev = int(existing[0])
                        dst_upd = float(existing[1])
                        dst_user_md = str(existing[2] or "")
                        src_wins = (src_rev, src_upd) > (dst_rev, dst_upd)
                        losing_md = dst_user_md if src_wins else src_user_md
                        losing_rev = dst_rev if src_wins else src_rev
                        if src_wins:
                            dst.execute(
                                upd_sql,
                                [*[vals[col_idx[c]] for c in upd_cols], uid, "default", pkey],
                            )
                        if losing_md.strip() and losing_md != (src_user_md if src_wins else dst_user_md):
                            receipt.wiki_conflicts += 1
                            if _table_exists(dst, "wiki_page_revisions"):
                                dst.execute(
                                    """INSERT INTO wiki_page_revisions (
                                        revision_id, user_id, workspace_id, page_key,
                                        base_compiled_rev, author_kind, status, compiled_md,
                                        user_section_md, diff_summary, model_id, safety_checked,
                                        created_at, decided_at
                                    ) VALUES (?, ?, 'default', ?, ?, 'user_edit', 'pending_review', '', ?, ?, '', 1, ?, NULL)""",
                                    (
                                        f"rev_merge_{uuid.uuid4().hex[:16]}",
                                        uid,
                                        pkey,
                                        losing_rev,
                                        losing_md,
                                        f"Preserved losing user_section_md from workspace {ws_id}",
                                        time.time(),
                                    ),
                                )
                        deduped += 1
                _record_count("wiki_pages", src_rows=len(rows), inserted=inserted, deduped=deduped)

            # All remaining Layer 4 tables (S5 reading_quiz_*, S10 remaining, S12 remaining)
            remaining_tables = (
                "reading_quiz_pending",
                "reading_quiz_rewards",
                "goal_graded_diagnostics",
                "goal_graded_node_overrides",
                "growth_keepsakes",
                "kc_aliases_legacy_v1",
                "lecture_session_checkpoints",
                "partner_bonds",
                "practice_blindspot_dismissals",
                "practice_boss_trials",
                "practice_distractor_misconceptions",
                "practice_drafts",
                "practice_imports",
                "practice_placement_sessions",
                "practice_reminder_prefs",
                "study_rhythm_prefs",
                "synergy_chapter_outcomes",
                "synergy_ecosystem_pool",
                "synergy_routing_ledger",
                "user_achievements",
                "workspace_preferences",
                "pdf_precise_anchors",
                "wiki_compile_outbox",
                "wiki_external_ingest_items",
                "wiki_lint_findings",
                "wiki_obsidian_mirror_state",
                "wiki_page_revisions",
            )
            for tbl in remaining_tables:
                cols = _common_cols(tbl)
                if not cols:
                    continue
                sel = ", ".join(_quote(c) for c in cols)
                rows = src.execute(f"SELECT {sel} FROM {_quote(tbl)}").fetchall()  # nosec B608
                col_idx = {c: i for i, c in enumerate(cols)}
                ins_sql = (
                    f"INSERT OR IGNORE INTO {_quote(tbl)} ({', '.join(_quote(c) for c in cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})"
                )
                ws_cfg = CANONICAL_WS_DEFAULTS.get(tbl)
                inserted = deduped = 0
                for raw in rows:
                    vals = list(raw)
                    if ws_cfg and ws_cfg[0] in col_idx:
                        vals[col_idx[ws_cfg[0]]] = ws_cfg[1]
                    if tbl == "kc_aliases_legacy_v1" and "canonical_kc_id" in col_idx:
                        ck = str(vals[col_idx["canonical_kc_id"]])
                        vals[col_idx["canonical_kc_id"]] = kc_map.get(ck, ck)
                    if "path_id" in col_idx and vals[col_idx["path_id"]]:
                        pid = str(vals[col_idx["path_id"]])
                        vals[col_idx["path_id"]] = p_map.get(pid, pid)
                    for kcol in ("atlas_kc_id", "target_kc_id"):
                        if kcol in col_idx and vals[col_idx[kcol]]:
                            kv = str(vals[col_idx[kcol]])
                            vals[col_idx[kcol]] = kc_map.get(kv, kv)
                    cur = dst.execute(ins_sql, vals)
                    inserted += int(cur.rowcount > 0)
                    deduped += int(cur.rowcount == 0)
                _record_count(tbl, src_rows=len(rows), inserted=inserted, deduped=deduped)

            # --- Layer 5: Recreate saved triggers, FSRS-6 replay, rebuild_kc_projections, FK & integrity checks ---
            for _, trig_sql in saved_triggers:
                dst.execute(trig_sql)

            if merged_entry_ids:
                receipt.fsrs_replayed_entries = _recompute_fsrs_states_for_entries(
                    dst, merged_entry_ids, db_path=dst_path
                )

            if affected_kcs:
                from deeptutor.services.cognition.store import rebuild_kc_projections

                for uid, kc_id in sorted(affected_kcs):
                    rebuild_kc_projections(
                        dst, user_id=uid, workspace_id="default", kc_id=kc_id
                    )
                    receipt.rebuilt_kcs += 1

            fk_errs = dst.execute("PRAGMA foreign_key_check").fetchall()
            if fk_errs:
                raise MigrationVerificationError(
                    f"Foreign key violation after merging {ws_id}: {fk_errs[:5]}"
                )
            integ = dst.execute("PRAGMA integrity_check(10)").fetchall()
            if integ != [("ok",)]:
                raise MigrationVerificationError(
                    f"Integrity check failed after merging {ws_id}: {integ}"
                )
            dst.commit()
            return receipt
        except BaseException:
            dst.rollback()
            raise


def _rewrite_default_chat_db_paths_and_uris(
    dst_path: Path,
    *,
    path_id_map: dict[str, str],
    uri_rewriter: Callable[[str], str],
    merged_ws_ids: set[str],
) -> int:
    """Update existing default chat_history.db rows for loser path_ids and merged URIs."""
    if not dst_path.is_file():
        return 0
    changed = 0
    with open_sqlite(dst_path, timeout=30.0) as dst:
        dst.execute("BEGIN IMMEDIATE")
        if path_id_map:
            for tbl, col in (
                ("notebook_entries", "mastery_path_id"),
                ("assessment_attempts", "mastery_path_id"),
                ("cognitive_evidence_log", "path_id"),
                ("kc_objective_links", "path_id"),
                ("practice_chapter_checkpoints", "path_id"),
                ("practice_placement_sessions", "path_id"),
            ):
                if not _table_exists(dst, tbl):
                    continue
                if col not in set(_table_columns(dst, tbl)):
                    continue
                for loser, winner in path_id_map.items():
                    if tbl == "kc_objective_links":
                        # Avoid PK collision if winner already has the objective link.
                        dst.execute(
                            "DELETE FROM kc_objective_links WHERE path_id = ? AND EXISTS ("
                            "SELECT 1 FROM kc_objective_links w WHERE w.user_id=kc_objective_links.user_id "
                            "AND w.workspace_id=kc_objective_links.workspace_id "
                            "AND w.path_id=? AND w.objective_id=kc_objective_links.objective_id "
                            "AND w.kc_id=kc_objective_links.kc_id)",
                            (loser, winner),
                        )
                    cur = dst.execute(
                        f"UPDATE {_quote(tbl)} SET {_quote(col)} = ? WHERE {_quote(col)} = ?",  # nosec B608
                        (winner, loser),
                    )
                    changed += int(cur.rowcount or 0)
            if _table_exists(dst, "sessions"):
                for sid, pref_raw in dst.execute("SELECT id, preferences_json FROM sessions").fetchall():
                    if not pref_raw:
                        continue
                    try:
                        obj = json.loads(pref_raw)
                        if isinstance(obj, dict):
                            mod = False
                            for k in ("mastery_path_id", "path_id", "active_path_id"):
                                if isinstance(obj.get(k), str) and obj[k] in path_id_map:
                                    obj[k] = path_id_map[obj[k]]
                                    mod = True
                            if mod:
                                dst.execute(
                                    "UPDATE sessions SET preferences_json=? WHERE id=?",
                                    (json.dumps(obj, ensure_ascii=False), sid),
                                )
                                changed += 1
                    except ValueError:
                        pass

        if merged_ws_ids:
            # Rewrite any lingering merged dt_workspace / workspace-items URIs in default rows.
            for tbl, pk_col, text_cols in (
                ("messages", "id", ("content", "attachments_json", "events_json", "metadata_json")),
                ("notebook_entries", "id", ("question", "explanation", "user_answer", "user_answer_images_json", "ai_judgment")),
                ("turn_events", "id", ("content", "metadata_json")),
                ("practice_attempt_artifacts", "artifact_id", ("scratchpad_images_json", "feedback_summary")),
            ):
                if not _table_exists(dst, tbl):
                    continue
                present = [c for c in text_cols if c in set(_table_columns(dst, tbl))]
                if not present:
                    continue
                sel = ", ".join(_quote(c) for c in present)
                for row in dst.execute(f"SELECT {_quote(pk_col)}, {sel} FROM {_quote(tbl)}"):  # nosec B608
                    pk_val = row[0]
                    for idx, cname in enumerate(present, start=1):
                        val = row[idx]
                        if isinstance(val, str) and "ws_" in val:
                            new_val = uri_rewriter(val)
                            if new_val != val:
                                dst.execute(
                                    f"UPDATE {_quote(tbl)} SET {_quote(cname)} = ? WHERE {_quote(pk_col)} = ?",  # nosec B608
                                    (new_val, pk_val),
                                )
                                changed += 1
        dst.commit()
    return changed


# --------------------------------------------------------------------------- #
# Secondary Stores: mastery.sqlite3, reading/_catalog, ai_artifact_cache,
# doc_hub, vector_meta, doc_fts, knowledge_bases
# --------------------------------------------------------------------------- #


def _union_merge_mastery_state(
    winner_state: dict[str, Any], loser_state: dict[str, Any], winner_path_id: str, max_rev: int
) -> dict[str, Any]:
    merged = json.loads(json.dumps(winner_state))
    merged["book_id"] = winner_path_id
    merged["version"] = max_rev + 1
    merged["updated_at"] = max(
        float(winner_state.get("updated_at") or 0.0),
        float(loser_state.get("updated_at") or 0.0),
    )

    # Max mastery levels
    m_lvl = dict(merged.get("mastery_levels") or {})
    for kp, val in (loser_state.get("mastery_levels") or {}).items():
        if kp not in m_lvl or float(val) > float(m_lvl[kp]):
            m_lvl[kp] = val
    merged["mastery_levels"] = m_lvl

    # Boolean OR qualitative mastery
    q_mast = dict(merged.get("qualitative_mastery") or {})
    for kp, val in (loser_state.get("qualitative_mastery") or {}).items():
        q_mast[kp] = bool(q_mast.get(kp)) or bool(val)
    merged["qualitative_mastery"] = q_mast

    # Dict unions (winner wins on key collision, except repetition_states keeps higher review_count/last_review_at)
    for dkey in (
        "knowledge_types",
        "lesson_evidence",
        "assessment_evidence",
        "learner_mastery_overrides",
        "deferred_objectives",
        "explained_objectives",
        "placement_test_outs",
        "placement_advisory_scores",
        "lesson_phase_states",
        "step_scaffold_sessions",
        "worked_example_viewed",
        "familiar_progress",
        "review_decay_warnings",
    ):
        base = dict(merged.get(dkey) or {})
        for k, v in (loser_state.get(dkey) or {}).items():
            if k not in base:
                base[k] = v
        merged[dkey] = base

    rep = dict(merged.get("repetition_states") or {})
    for k, v in (loser_state.get("repetition_states") or {}).items():
        if k not in rep:
            rep[k] = v
        elif isinstance(v, dict) and isinstance(rep[k], dict):
            w_key = (int(rep[k].get("review_count") or 0), float(rep[k].get("last_review_at") or 0.0))
            l_key = (int(v.get("review_count") or 0), float(v.get("last_review_at") or 0.0))
            if l_key > w_key:
                rep[k] = v
    merged["repetition_states"] = rep

    # List unions
    q_att = list(merged.get("quiz_attempts") or [])
    seen_q = {
        (a.get("question_id"), a.get("knowledge_point_id"), a.get("timestamp"))
        for a in q_att
        if isinstance(a, dict)
    }
    for a in loser_state.get("quiz_attempts") or []:
        if isinstance(a, dict):
            sig = (a.get("question_id"), a.get("knowledge_point_id"), a.get("timestamp"))
            if sig not in seen_q:
                seen_q.add(sig)
                q_att.append(a)
    merged["quiz_attempts"] = q_att

    errs = list(merged.get("error_records") or [])
    seen_e = {e.get("id") for e in errs if isinstance(e, dict)}
    for e in loser_state.get("error_records") or []:
        if isinstance(e, dict) and e.get("id") not in seen_e:
            seen_e.add(e.get("id"))
            errs.append(e)
    merged["error_records"] = errs

    evs = list(merged.get("learning_evidence") or [])
    seen_ev = {
        (ev.get("evidence_id") or (ev.get("question_id"), ev.get("knowledge_point_id"), ev.get("timestamp")))
        for ev in evs
        if isinstance(ev, dict)
    }
    for ev in loser_state.get("learning_evidence") or []:
        if isinstance(ev, dict):
            sig = ev.get("evidence_id") or (ev.get("question_id"), ev.get("knowledge_point_id"), ev.get("timestamp"))
            if sig not in seen_ev:
                seen_ev.add(sig)
                evs.append(ev)
    merged["learning_evidence"] = evs

    if not merged.get("modules") and loser_state.get("modules"):
        merged["modules"] = loser_state["modules"]
    return merged


def merge_mastery_dbs(
    dst_mastery_db: Path,
    src_mastery_dbs: list[tuple[str, Path]],
) -> tuple[dict[str, str], dict[str, Any]]:
    """Merge all 12 tables of mastery.sqlite3 with split-brain resolution (U-18)."""
    path_id_map: dict[str, str] = {}
    summary: dict[str, Any] = {"conflicts": [], "merged_paths": 0, "inserted_paths": 0}
    existing_srcs = [(ws_id, p) for ws_id, p in src_mastery_dbs if p.is_file()]
    if not existing_srcs:
        return path_id_map, summary

    # Bootstrap dst mastery schema if needed via LearningStore
    from deeptutor.learning.storage import LearningStore

    LearningStore(root=dst_mastery_db.parent)

    @dataclass
    class _PathCandidate:
        source_label: str
        db_path: Path
        path_id: str
        atlas_subject_id: str
        ev_count: int
        revision: int
        created_at: float
        updated_at: float
        owner_session_id: str
        state: dict[str, Any]

    candidates: list[_PathCandidate] = []
    all_dbs = [("default", dst_mastery_db)] + existing_srcs
    for label, dbp in all_dbs:
        if not dbp.is_file():
            continue
        with _read_only_conn(dbp) as ro:
            if not _table_exists(ro, "mastery_paths"):
                continue
            cols = set(_table_columns(ro, "mastery_paths"))
            owner_sel = "owner_session_id" if "owner_session_id" in cols else "''"
            for pid, sjson, rev, cat, upd, osid in ro.execute(
                f"SELECT path_id, state_json, revision, created_at, updated_at, {owner_sel} FROM mastery_paths"  # nosec B608
            ):
                state = json.loads(sjson)
                subj = str(state.get("atlas_subject_id") or "").strip()
                ev_cnt = 0
                if _table_exists(ro, "mastery_learning_evidence"):
                    ev_cnt = int(
                        ro.execute(
                            "SELECT COUNT(*) FROM mastery_learning_evidence WHERE path_id=?",
                            (pid,),
                        ).fetchone()[0]
                    )
                candidates.append(
                    _PathCandidate(
                        source_label=label,
                        db_path=dbp,
                        path_id=str(pid),
                        atlas_subject_id=subj,
                        ev_count=ev_cnt,
                        revision=int(rev),
                        created_at=float(cat),
                        updated_at=float(upd),
                        owner_session_id=str(osid or ""),
                        state=state,
                    )
                )

    # Group by non-empty atlas_subject_id
    by_subj: dict[str, list[_PathCandidate]] = {}
    for c in candidates:
        if c.atlas_subject_id:
            by_subj.setdefault(c.atlas_subject_id, []).append(c)

    merged_winners: dict[str, tuple[_PathCandidate, dict[str, Any], int, float, float, str]] = {}
    for subj, grp in by_subj.items():
        distinct_ids = {c.path_id for c in grp}
        if len(distinct_ids) <= 1:
            continue
        winner = max(grp, key=lambda c: (c.ev_count, c.revision, c.updated_at))
        max_rev = max(c.revision for c in grp)
        min_created = min(c.created_at for c in grp)
        max_updated = max(c.updated_at for c in grp)
        owner_sid = winner.owner_session_id or next(
            (c.owner_session_id for c in grp if c.owner_session_id), ""
        )
        merged_state = dict(winner.state)
        for c in grp:
            if c.path_id != winner.path_id:
                path_id_map[c.path_id] = winner.path_id
                merged_state = _union_merge_mastery_state(
                    merged_state, c.state, winner.path_id, max_rev
                )
        merged_winners[winner.path_id] = (
            winner,
            merged_state,
            max_rev + 1,
            min_created,
            max_updated,
            owner_sid,
        )
        summary["conflicts"].append(
            {
                "atlas_subject_id": subj,
                "winner_path_id": winner.path_id,
                "loser_path_ids": sorted(pid for pid in distinct_ids if pid != winner.path_id),
            }
        )

    with open_sqlite(dst_mastery_db, timeout=30.0) as dst:
        dst.execute("PRAGMA foreign_keys = ON")
        dst.execute("BEGIN IMMEDIATE")

        # 1. Materialize merged winners & repoint any losers already in dst BEFORE deleting losers!
        for winner_id, (w_cand, m_state, new_rev, min_cat, max_upd, owner_sid) in merged_winners.items():
            sjson = json.dumps(m_state, ensure_ascii=False)
            exists_w = dst.execute(
                "SELECT 1 FROM mastery_paths WHERE path_id=?", (winner_id,)
            ).fetchone()
            if exists_w:
                dst.execute(
                    "UPDATE mastery_paths SET state_json=?, revision=?, updated_at=?, owner_session_id=? WHERE path_id=?",
                    (sjson, new_rev, max_upd, owner_sid, winner_id),
                )
            else:
                dst.execute(
                    "INSERT INTO mastery_paths (path_id, state_json, revision, created_at, updated_at, owner_session_id) VALUES (?, ?, ?, ?, ?, ?)",
                    (winner_id, sjson, new_rev, min_cat, max_upd, owner_sid),
                )

        for loser_id, winner_id in list(path_id_map.items()):
            if not dst.execute(
                "SELECT 1 FROM mastery_paths WHERE path_id=?", (loser_id,)
            ).fetchone():
                continue
            _repoint_dst_mastery_children(dst, loser_id=loser_id, winner_id=winner_id)
            dst.execute("DELETE FROM mastery_paths WHERE path_id=?", (loser_id,))

        # 2. Merge each source mastery.sqlite3
        for _ws_id, src_db in existing_srcs:
            with _read_only_conn(src_db) as src:
                _merge_single_mastery_src(dst, src, path_id_map, merged_winners, summary)

        fk_errs = dst.execute("PRAGMA foreign_key_check").fetchall()
        if fk_errs:
            raise MigrationVerificationError(f"mastery.sqlite3 FK violation: {fk_errs[:5]}")
        dst.commit()
    return path_id_map, summary


def _repoint_dst_mastery_children(
    dst: sqlite3.Connection, *, loser_id: str, winner_id: str
) -> None:
    # mastery_topic_meta
    if _table_exists(dst, "mastery_topic_meta"):
        l_meta = dst.execute(
            "SELECT goal, description, emoji FROM mastery_topic_meta WHERE path_id=?", (loser_id,)
        ).fetchone()
        if l_meta is not None:
            w_meta = dst.execute(
                "SELECT goal, description, emoji FROM mastery_topic_meta WHERE path_id=?", (winner_id,)
            ).fetchone()
            if w_meta is None:
                dst.execute(
                    "UPDATE mastery_topic_meta SET path_id=? WHERE path_id=?", (winner_id, loser_id)
                )
            else:
                goal = w_meta[0] or l_meta[0]
                desc = w_meta[1] or l_meta[1]
                emoji = w_meta[2] if w_meta[2] and w_meta[2] != "🧭" else (l_meta[2] or w_meta[2])
                dst.execute(
                    "UPDATE mastery_topic_meta SET goal=?, description=?, emoji=? WHERE path_id=?",
                    (goal, desc, emoji, winner_id),
                )
                dst.execute("DELETE FROM mastery_topic_meta WHERE path_id=?", (loser_id,))

    # mastery_topic_sources
    if _table_exists(dst, "mastery_topic_sources"):
        dst.execute("UPDATE OR IGNORE mastery_topic_sources SET path_id=? WHERE path_id=?", (winner_id, loser_id))
        dst.execute("DELETE FROM mastery_topic_sources WHERE path_id=?", (loser_id,))

    # mastery_path_sessions (unique session_id via idx_mastery_sessions_membership)
    if _table_exists(dst, "mastery_path_sessions"):
        dst.execute(
            "UPDATE OR IGNORE mastery_path_sessions SET path_id=? WHERE path_id=?",
            (winner_id, loser_id),
        )
        dst.execute("DELETE FROM mastery_path_sessions WHERE path_id=?", (loser_id,))

    # mastery_interactions (unique active interaction per path)
    if _table_exists(dst, "mastery_interactions"):
        has_active_w = dst.execute(
            "SELECT 1 FROM mastery_interactions WHERE path_id=? AND status IN ('registered','awaiting_input','answered') LIMIT 1",
            (winner_id,),
        ).fetchone()
        if has_active_w:
            dst.execute(
                "UPDATE mastery_interactions SET status='abandoned' WHERE path_id=? AND status IN ('registered','awaiting_input','answered')",
                (loser_id,),
            )
        dst.execute("UPDATE mastery_interactions SET path_id=? WHERE path_id=?", (winner_id, loser_id))

    # mastery_events
    if _table_exists(dst, "mastery_events"):
        max_rev = int(
            dst.execute(
                "SELECT COALESCE(MAX(revision), 0) FROM mastery_events WHERE path_id=?", (winner_id,)
            ).fetchone()[0]
        )
        dst.execute(
            "UPDATE mastery_events SET path_id=?, revision = revision + ? WHERE path_id=?",
            (winner_id, max_rev, loser_id),
        )

    # mastery_learning_evidence (re-index ordinal)
    if _table_exists(dst, "mastery_learning_evidence"):
        next_ord = int(
            dst.execute(
                "SELECT COALESCE(MAX(ordinal), -1) + 1 FROM mastery_learning_evidence WHERE path_id=?",
                (winner_id,),
            ).fetchone()[0]
        )
        l_rows = dst.execute(
            "SELECT ordinal FROM mastery_learning_evidence WHERE path_id=? ORDER BY ordinal ASC",
            (loser_id,),
        ).fetchall()
        for (old_ord,) in l_rows:
            dst.execute(
                "UPDATE mastery_learning_evidence SET path_id=?, ordinal=? WHERE path_id=? AND ordinal=?",
                (winner_id, next_ord, loser_id, old_ord),
            )
            next_ord += 1

    # mastery_path_leases
    if _table_exists(dst, "mastery_path_leases"):
        if dst.execute("SELECT 1 FROM mastery_path_leases WHERE path_id=?", (winner_id,)).fetchone():
            dst.execute("DELETE FROM mastery_path_leases WHERE path_id=?", (loser_id,))
        else:
            dst.execute("UPDATE mastery_path_leases SET path_id=? WHERE path_id=?", (winner_id, loser_id))

    # cognitive_projection_receipts (optional)
    if _table_exists(dst, "cognitive_projection_receipts"):
        dst.execute(
            "INSERT OR IGNORE INTO cognitive_projection_receipts (path_id, objective_id, sequence, baseline_json) "
            "SELECT ?, objective_id, sequence, baseline_json FROM cognitive_projection_receipts WHERE path_id=?",
            (winner_id, loser_id),
        )
        dst.execute("DELETE FROM cognitive_projection_receipts WHERE path_id=?", (loser_id,))


def _merge_single_mastery_src(
    dst: sqlite3.Connection,
    src: sqlite3.Connection,
    path_id_map: dict[str, str],
    merged_winners: dict[str, Any],
    summary: dict[str, Any],
) -> None:
    def _cols(tbl: str) -> list[str]:
        if not _table_exists(src, tbl) or not _table_exists(dst, tbl):
            return []
        dset = set(_table_columns(dst, tbl))
        return [c for c in _table_columns(src, tbl) if c in dset]

    # 1. mastery_paths (non-conflicting paths)
    cols = _cols("mastery_paths")
    if cols:
        sel = ", ".join(_quote(c) for c in cols)
        cidx = {c: i for i, c in enumerate(cols)}
        ins_sql = (
            f"INSERT OR IGNORE INTO mastery_paths ({', '.join(_quote(c) for c in cols)}) "
            f"VALUES ({', '.join('?' for _ in cols)})"
        )
        for raw in src.execute(f"SELECT {sel} FROM mastery_paths"):  # nosec B608
            pid = str(raw[cidx["path_id"]])
            if pid in path_id_map or pid in merged_winners:
                continue
            cur = dst.execute(ins_sql, raw)
            summary["inserted_paths"] += int(cur.rowcount > 0)

    # 2. mastery_topic_meta
    cols = _cols("mastery_topic_meta")
    if cols:
        sel = ", ".join(_quote(c) for c in cols)
        cidx = {c: i for i, c in enumerate(cols)}
        ins_sql = (
            f"INSERT OR IGNORE INTO mastery_topic_meta ({', '.join(_quote(c) for c in cols)}) "
            f"VALUES ({', '.join('?' for _ in cols)})"
        )
        for raw in src.execute(f"SELECT {sel} FROM mastery_topic_meta"):  # nosec B608
            vals = list(raw)
            pid = path_id_map.get(str(vals[cidx["path_id"]]), str(vals[cidx["path_id"]]))
            vals[cidx["path_id"]] = pid
            existing = dst.execute(
                "SELECT goal, description, emoji FROM mastery_topic_meta WHERE path_id=?", (pid,)
            ).fetchone()
            if existing is None:
                dst.execute(ins_sql, vals)
            else:
                s_goal = str(vals[cidx["goal"]] or "") if "goal" in cidx else ""
                s_desc = str(vals[cidx["description"]] or "") if "description" in cidx else ""
                s_emoji = str(vals[cidx["emoji"]] or "") if "emoji" in cidx else ""
                dst.execute(
                    "UPDATE mastery_topic_meta SET goal=?, description=?, emoji=? WHERE path_id=?",
                    (
                        existing[0] or s_goal,
                        existing[1] or s_desc,
                        existing[2] if existing[2] and existing[2] != "🧭" else (s_emoji or existing[2]),
                        pid,
                    ),
                )

    # 3. mastery_topic_sources
    cols = _cols("mastery_topic_sources")
    if cols:
        sel = ", ".join(_quote(c) for c in cols)
        cidx = {c: i for i, c in enumerate(cols)}
        ins_sql = (
            f"INSERT OR IGNORE INTO mastery_topic_sources ({', '.join(_quote(c) for c in cols)}) "
            f"VALUES ({', '.join('?' for _ in cols)})"
        )
        for raw in src.execute(f"SELECT {sel} FROM mastery_topic_sources"):  # nosec B608
            vals = list(raw)
            vals[cidx["path_id"]] = path_id_map.get(str(vals[cidx["path_id"]]), str(vals[cidx["path_id"]]))
            dst.execute(ins_sql, vals)

    # 4. mastery_path_sessions
    cols = _cols("mastery_path_sessions")
    if cols:
        sel = ", ".join(_quote(c) for c in cols)
        cidx = {c: i for i, c in enumerate(cols)}
        ins_sql = (
            f"INSERT OR IGNORE INTO mastery_path_sessions ({', '.join(_quote(c) for c in cols)}) "
            f"VALUES ({', '.join('?' for _ in cols)})"
        )
        for raw in src.execute(f"SELECT {sel} FROM mastery_path_sessions"):  # nosec B608
            vals = list(raw)
            vals[cidx["path_id"]] = path_id_map.get(str(vals[cidx["path_id"]]), str(vals[cidx["path_id"]]))
            dst.execute(ins_sql, vals)

    # 5. mastery_interactions
    cols = _cols("mastery_interactions")
    if cols:
        sel = ", ".join(_quote(c) for c in cols)
        cidx = {c: i for i, c in enumerate(cols)}
        ins_sql = (
            f"INSERT OR IGNORE INTO mastery_interactions ({', '.join(_quote(c) for c in cols)}) "
            f"VALUES ({', '.join('?' for _ in cols)})"
        )
        for raw in src.execute(f"SELECT {sel} FROM mastery_interactions"):  # nosec B608
            vals = list(raw)
            pid = path_id_map.get(str(vals[cidx["path_id"]]), str(vals[cidx["path_id"]]))
            vals[cidx["path_id"]] = pid
            if "status" in cidx and vals[cidx["status"]] in ("registered", "awaiting_input", "answered"):
                if dst.execute(
                    "SELECT 1 FROM mastery_interactions WHERE path_id=? AND status IN ('registered','awaiting_input','answered') LIMIT 1",
                    (pid,),
                ).fetchone():
                    vals[cidx["status"]] = "abandoned"
            dst.execute(ins_sql, vals)

    # 6. mastery_events (strip AI id, offset revision if merged)
    cols = _cols("mastery_events")
    if cols:
        non_pk_cols = [c for c in cols if c != "id"]
        sel = ", ".join(_quote(c) for c in non_pk_cols)
        cidx = {c: i for i, c in enumerate(non_pk_cols)}
        ins_sql = (
            f"INSERT INTO mastery_events ({', '.join(_quote(c) for c in non_pk_cols)}) "
            f"VALUES ({', '.join('?' for _ in non_pk_cols)})"
        )
        rev_offsets: dict[str, int] = {}
        for raw in src.execute(f"SELECT {sel} FROM mastery_events ORDER BY id ASC"):  # nosec B608
            vals = list(raw)
            old_pid = str(vals[cidx["path_id"]])
            pid = path_id_map.get(old_pid, old_pid)
            vals[cidx["path_id"]] = pid
            if pid not in rev_offsets:
                rev_offsets[pid] = int(
                    dst.execute(
                        "SELECT COALESCE(MAX(revision), 0) FROM mastery_events WHERE path_id=?", (pid,)
                    ).fetchone()[0]
                )
            if old_pid in path_id_map or pid in merged_winners:
                vals[cidx["revision"]] = int(vals[cidx["revision"]]) + rev_offsets[pid]
            dst.execute(ins_sql, vals)

    # 7. mastery_learning_evidence (re-index ordinal per path_id)
    cols = _cols("mastery_learning_evidence")
    if cols:
        sel = ", ".join(_quote(c) for c in cols)
        cidx = {c: i for i, c in enumerate(cols)}
        ins_sql = (
            f"INSERT OR IGNORE INTO mastery_learning_evidence ({', '.join(_quote(c) for c in cols)}) "
            f"VALUES ({', '.join('?' for _ in cols)})"
        )
        next_ords: dict[str, int] = {}
        for raw in src.execute(f"SELECT {sel} FROM mastery_learning_evidence ORDER BY path_id ASC, ordinal ASC"):  # nosec B608
            vals = list(raw)
            pid = path_id_map.get(str(vals[cidx["path_id"]]), str(vals[cidx["path_id"]]))
            vals[cidx["path_id"]] = pid
            if pid not in next_ords:
                next_ords[pid] = int(
                    dst.execute(
                        "SELECT COALESCE(MAX(ordinal), -1) + 1 FROM mastery_learning_evidence WHERE path_id=?",
                        (pid,),
                    ).fetchone()[0]
                )
            vals[cidx["ordinal"]] = next_ords[pid]
            next_ords[pid] += 1
            dst.execute(ins_sql, vals)

    # 8. mastery_path_leases, mastery_review_strategies, mastery_schema_migrations, reading_activities
    for tbl in (
        "mastery_path_leases",
        "mastery_review_strategies",
        "mastery_schema_migrations",
        "reading_activities",
    ):
        cols = _cols(tbl)
        if not cols:
            continue
        sel = ", ".join(_quote(c) for c in cols)
        cidx = {c: i for i, c in enumerate(cols)}
        ins_sql = (
            f"INSERT OR IGNORE INTO {_quote(tbl)} ({', '.join(_quote(c) for c in cols)}) "
            f"VALUES ({', '.join('?' for _ in cols)})"
        )
        for raw in src.execute(f"SELECT {sel} FROM {_quote(tbl)}"):  # nosec B608
            vals = list(raw)
            if "path_id" in cidx:
                vals[cidx["path_id"]] = path_id_map.get(str(vals[cidx["path_id"]]), str(vals[cidx["path_id"]]))
            dst.execute(ins_sql, vals)

    # 9. reading_progress (keep max furthest_* & newer latest_*)
    cols = _cols("reading_progress")
    if cols:
        sel = ", ".join(_quote(c) for c in cols)
        ins_sql = (
            f"INSERT INTO reading_progress ({', '.join(_quote(c) for c in cols)}) "
            f"VALUES ({', '.join('?' for _ in cols)}) "
            "ON CONFLICT(material_id) DO UPDATE SET "
            "latest_locator=CASE WHEN excluded.updated_at > reading_progress.updated_at THEN excluded.latest_locator ELSE reading_progress.latest_locator END, "
            "latest_percentage=CASE WHEN excluded.updated_at > reading_progress.updated_at THEN excluded.latest_percentage ELSE reading_progress.latest_percentage END, "
            "furthest_locator=MAX(reading_progress.furthest_locator, excluded.furthest_locator), "
            "furthest_percentage=MAX(reading_progress.furthest_percentage, excluded.furthest_percentage), "
            "updated_at=MAX(reading_progress.updated_at, excluded.updated_at)"
        )
        for raw in src.execute(f"SELECT {sel} FROM reading_progress"):  # nosec B608
            dst.execute(ins_sql, raw)


def merge_reading_and_caches(
    dst_reading_dir: Path,
    src_reading_dirs: list[Path],
    *,
    dedup_by_hash: dict[str, Path] | None = None,
) -> dict[str, int]:
    """Merge reading/_catalog.sqlite3, ai_artifact_cache.sqlite3, and material folders."""
    stats = {"materials_added": 0, "workspaces_added": 0, "artifact_rows": 0}
    srcs = [d for d in src_reading_dirs if d.is_dir()]
    if not srcs:
        return stats

    from deeptutor.reading.catalog_store import ReadingCatalogStore

    dst_reading_dir.mkdir(parents=True, exist_ok=True)
    has_any_catalog = any((d / "_catalog.sqlite3").is_file() for d in srcs)
    if has_any_catalog:
        ReadingCatalogStore(dst_reading_dir)

    dst_cat = dst_reading_dir / "_catalog.sqlite3"
    dst_art = dst_reading_dir / "ai_artifact_cache.sqlite3"

    for sdir in srcs:
        # Copy material & non-DB folders
        for item in sorted(sdir.iterdir()):
            if item.name.endswith((".sqlite3", ".sqlite3-wal", ".sqlite3-shm", ".lock")):
                continue
            target = dst_reading_dir / item.name
            if item.is_dir():
                for root_d, _dirs, files in os.walk(item, followlinks=False):
                    rel_d = Path(root_d).relative_to(sdir)
                    for fname in files:
                        sf = _safe_rel_path(sdir, rel_d / fname)
                        df = _safe_rel_path(dst_reading_dir, rel_d / fname)
                        _copy_or_hardlink_file(sf, df, dedup_by_hash=dedup_by_hash)
            elif item.is_file():
                _copy_or_hardlink_file(item, target, dedup_by_hash=dedup_by_hash)

        # Merge _catalog.sqlite3
        src_cat = sdir / "_catalog.sqlite3"
        if src_cat.is_file() and dst_cat.is_file():
            with open_sqlite(dst_cat, timeout=30.0) as dst, _read_only_conn(src_cat) as src:
                dst.execute("PRAGMA foreign_keys = ON")
                dst.execute("BEGIN IMMEDIATE")
                dst_mat_ids = {
                    str(r[0]) for r in dst.execute("SELECT material_id FROM reading_materials")
                }

                def _copy_cat_tbl(tbl: str, conflict: str = "OR IGNORE") -> int:
                    if not _table_exists(src, tbl):
                        return 0
                    if not _table_exists(dst, tbl):
                        ddl = src.execute(
                            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (tbl,)
                        ).fetchone()
                        if ddl and ddl[0]:
                            dst.execute(
                                re.sub(
                                    r"^\s*CREATE\s+TABLE\s+(?!IF\s+NOT\s+EXISTS\b)",
                                    "CREATE TABLE IF NOT EXISTS ",
                                    str(ddl[0]),
                                    count=1,
                                    flags=re.IGNORECASE,
                                )
                            )
                    dset = set(_table_columns(dst, tbl))
                    cols = [c for c in _table_columns(src, tbl) if c in dset]
                    if not cols:
                        return 0
                    sel = ", ".join(_quote(c) for c in cols)
                    sql = (
                        f"INSERT {conflict} INTO {_quote(tbl)} ({', '.join(_quote(c) for c in cols)}) "
                        f"VALUES ({', '.join('?' for _ in cols)})"
                    )
                    cidx = {c: i for i, c in enumerate(cols)}
                    cnt = 0
                    for raw in src.execute(f"SELECT {sel} FROM {_quote(tbl)}"):  # nosec B608
                        vals = list(raw)
                        if tbl == "reading_workspaces" and "active_material_id" in cidx:
                            amid = vals[cidx["active_material_id"]]
                            if amid and str(amid) not in dst_mat_ids:
                                vals[cidx["active_material_id"]] = None
                        if tbl == "reading_workspace_materials" and "tab_order" in cidx:
                            wid = str(vals[cidx["workspace_id"]])
                            tord = int(vals[cidx["tab_order"]])
                            if dst.execute(
                                "SELECT 1 FROM reading_workspace_materials WHERE workspace_id=? AND tab_order=?",
                                (wid, tord),
                            ).fetchone():
                                vals[cidx["tab_order"]] = int(
                                    dst.execute(
                                        "SELECT COALESCE(MAX(tab_order), -1) + 1 FROM reading_workspace_materials WHERE workspace_id=?",
                                        (wid,),
                                    ).fetchone()[0]
                                )
                        cur = dst.execute(sql, vals)
                        if tbl == "reading_materials" and cur.rowcount:
                            dst_mat_ids.add(str(vals[cidx["material_id"]]))
                        cnt += int(cur.rowcount > 0)
                    return cnt

                stats["materials_added"] += _copy_cat_tbl("reading_materials")
                stats["workspaces_added"] += _copy_cat_tbl("reading_workspaces")
                _copy_cat_tbl("reading_workspace_materials")
                _copy_cat_tbl("reading_workspace_sessions")
                _copy_cat_tbl("reading_session_links")
                _copy_cat_tbl("reading_chapter_studies")
                _copy_cat_tbl("reading_chapter_entries")
                _copy_cat_tbl("outcomes")
                _copy_cat_tbl("outcome_versions")
                _copy_cat_tbl("comparison_jobs")
                _copy_cat_tbl("paper_audit_state", conflict="OR REPLACE")

                if _table_exists(src, "lucern_store_versions"):
                    for feat, ver in src.execute("SELECT feature, version FROM lucern_store_versions"):
                        max_s = SUPPORTED_STORE_VERSIONS.get(str(feat), 1)
                        if int(ver) > max_s:
                            raise NewerStoreSchemaError(str(feat), int(ver), max_s, src_cat)
                        dst_v = 0
                        if _table_exists(dst, "lucern_store_versions"):
                            r = dst.execute(
                                "SELECT version FROM lucern_store_versions WHERE feature=?", (feat,)
                            ).fetchone()
                            dst_v = int(r[0]) if r else 0
                        record_store_version(dst, str(feat), max(int(ver), dst_v))
                dst.commit()

        # Merge ai_artifact_cache.sqlite3
        src_art = sdir / "ai_artifact_cache.sqlite3"
        if src_art.is_file():
            with open_sqlite(dst_art, timeout=30.0) as dst, _read_only_conn(src_art) as src:
                dst.execute("BEGIN IMMEDIATE")
                for (tname, ddl) in src.execute(
                    "SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND sql IS NOT NULL"
                ):
                    if not _table_exists(dst, tname):
                        dst.execute(
                            re.sub(
                                r"^\s*CREATE\s+TABLE\s+(?!IF\s+NOT\s+EXISTS\b)",
                                "CREATE TABLE IF NOT EXISTS ",
                                str(ddl),
                                count=1,
                                flags=re.IGNORECASE,
                            )
                        )
                    if tname == "lucern_store_versions":
                        for feat, ver in src.execute("SELECT feature, version FROM lucern_store_versions"):
                            max_s = SUPPORTED_STORE_VERSIONS.get(str(feat), 1)
                            if int(ver) > max_s:
                                raise NewerStoreSchemaError(str(feat), int(ver), max_s, src_art)
                            r = dst.execute(
                                "SELECT version FROM lucern_store_versions WHERE feature=?", (feat,)
                            ).fetchone()
                            record_store_version(dst, str(feat), max(int(ver), int(r[0]) if r else 0))
                        continue
                    dset = set(_table_columns(dst, tname))
                    cols = [c for c in _table_columns(src, tname) if c in dset]
                    if not cols:
                        continue
                    sel = ", ".join(_quote(c) for c in cols)
                    sql = (
                        f"INSERT OR REPLACE INTO {_quote(tname)} ({', '.join(_quote(c) for c in cols)}) "
                        f"VALUES ({', '.join('?' for _ in cols)})"
                    )
                    for raw in src.execute(f"SELECT {sel} FROM {_quote(tname)}"):  # nosec B608
                        dst.execute(sql, raw)
                        stats["artifact_rows"] += 1
                dst.commit()

    return stats


def merge_doc_hub_and_vectors(
    dst_user_dir: Path,
    src_user_dirs: list[Path],
    *,
    dedup_by_hash: dict[str, Path] | None = None,
) -> dict[str, Any]:
    """Merge doc_catalog.sqlite3 (13 tables), docs/, blobs/, vector_meta.sqlite3 (7 tables + IVF reset)."""
    stats: dict[str, Any] = {
        "new_doc_ids": [],
        "docs_merged": 0,
        "vector_slots_merged": 0,
        "ivf_reset_pools": [],
        "hardlink_savings_bytes": 0,
    }
    dst_hub_dir = dst_user_dir / "doc_hub"
    src_hubs = [u / "doc_hub" for u in src_user_dirs if (u / "doc_hub").is_dir()]
    if not src_hubs:
        return stats

    from deeptutor.services.doc_hub.catalog import DocumentHub

    dst_hub = DocumentHub(dst_user_dir)
    if any((sh / "doc_catalog.sqlite3").is_file() for sh in src_hubs):
        with dst_hub.connect():
            pass

    for shub in src_hubs:
        # 1. Copy blobs/, assets/, docs/
        for sub in ("blobs", "assets", "docs"):
            s_sub = shub / sub
            if not s_sub.is_dir():
                continue
            for root_d, _dirs, files in os.walk(s_sub, followlinks=False):
                rel_d = Path(root_d).relative_to(shub)
                for fname in files:
                    sf = _safe_rel_path(shub, rel_d / fname)
                    df = _safe_rel_path(dst_hub_dir, rel_d / fname)
                    _, saved = _copy_or_hardlink_file(
                        sf, df, dedup_by_hash=dedup_by_hash,
                        sha_hex=fname if (sub == "blobs" and len(fname) == 64) else None,
                    )
                    stats["hardlink_savings_bytes"] += saved

        # 2. Merge doc_catalog.sqlite3 (all 13 tables independently by doc_id, U-13)
        scat = shub / "doc_catalog.sqlite3"
        if scat.is_file() and dst_hub.db_path.is_file():
            with open_sqlite(dst_hub.db_path, timeout=30.0) as dst, _read_only_conn(scat) as src:
                dst.execute("PRAGMA foreign_keys = ON")
                dst.execute("BEGIN IMMEDIATE")
                for tbl in DOC_HUB_CATALOG_TABLES:
                    if not _table_exists(src, tbl) or not _table_exists(dst, tbl):
                        continue
                    dset = set(_table_columns(dst, tbl))
                    cols = [c for c in _table_columns(src, tbl) if c in dset]
                    if not cols:
                        continue
                    sel = ", ".join(_quote(c) for c in cols)
                    sql = (
                        f"INSERT OR IGNORE INTO {_quote(tbl)} ({', '.join(_quote(c) for c in cols)}) "
                        f"VALUES ({', '.join('?' for _ in cols)})"
                    )
                    cidx = {c: i for i, c in enumerate(cols)}
                    for raw in src.execute(f"SELECT {sel} FROM {_quote(tbl)}"):  # nosec B608
                        cur = dst.execute(sql, raw)
                        if tbl == "documents" and cur.rowcount:
                            doc_id = str(raw[cidx["doc_id"]])
                            stats["new_doc_ids"].append(doc_id)
                            stats["docs_merged"] += 1
                fk_errs = dst.execute("PRAGMA foreign_key_check").fetchall()
                if fk_errs:
                    raise MigrationVerificationError(f"doc_catalog FK violation: {fk_errs[:5]}")
                dst.commit()

        # 3. Merge vector_pools.sqlite3
        spools = shub / "vector_pools.sqlite3"
        dpools = dst_hub_dir / "vector_pools.sqlite3"
        if spools.is_file():
            with open_sqlite(dpools, timeout=30.0) as dst, _read_only_conn(spools) as src:
                dst.execute(
                    "CREATE TABLE IF NOT EXISTS pools(signature TEXT NOT NULL,policy TEXT NOT NULL,"
                    "modality TEXT NOT NULL,dim INTEGER NOT NULL,PRIMARY KEY(signature,policy,modality,dim))"
                )
                if _table_exists(src, "pools"):
                    for row in src.execute("SELECT signature, policy, modality, dim FROM pools"):
                        dst.execute("INSERT OR IGNORE INTO pools VALUES(?,?,?,?)", row)
                dst.commit()

        # 4. Merge vectors/<sig>/<mod>-<dim>/vector_meta.sqlite3 (U-15, U-23)
        svectors = shub / "vectors"
        if svectors.is_dir():
            for src_meta in sorted(svectors.rglob("vector_meta.sqlite3")):
                src_pool_dir = src_meta.parent
                rel_pool = src_pool_dir.relative_to(svectors)
                dst_pool_dir = dst_hub_dir / "vectors" / rel_pool
                dst_meta = dst_pool_dir / "vector_meta.sqlite3"

                if not dst_meta.is_file():
                    dst_pool_dir.mkdir(parents=True, exist_ok=True)
                    for item in sorted(src_pool_dir.iterdir()):
                        if not item.is_file():
                            continue
                        if item.name.endswith(("-wal", "-shm", "-journal", ".lock")):
                            continue
                        if item.name == "vector_meta.sqlite3":
                            _snapshot_sqlite(item, dst_meta)
                        elif item.name == "readers.sqlite3":
                            _snapshot_sqlite(item, dst_pool_dir / "readers.sqlite3")
                        else:
                            _copy_or_hardlink_file(
                                item, dst_pool_dir / item.name, dedup_by_hash=dedup_by_hash
                            )
                    continue

                # Both src and dst pool exist -> offset merge + IVF invalidation (U-23)
                with open_sqlite(dst_meta, timeout=30.0) as dst, _read_only_conn(src_meta) as src:
                    if not _table_exists(src, "chunks"):
                        continue
                    src_count = int(src.execute("SELECT COUNT(*) FROM chunks").fetchone()[0])
                    if src_count == 0:
                        continue
                    dst.execute("PRAGMA foreign_keys = ON")
                    dst.execute("BEGIN IMMEDIATE")
                    slot_offset = int(
                        dst.execute("SELECT COALESCE(MAX(slot), 0) FROM chunks").fetchone()[0]
                    )

                    # Copy files with collision check
                    file_name_map: dict[str, str] = {}
                    for fname, enc, rows_cnt in src.execute(
                        "SELECT name, encoding, rows FROM files"
                    ).fetchall():
                        new_name = str(fname)
                        if dst.execute("SELECT 1 FROM files WHERE name=?", (new_name,)).fetchone():
                            new_name = f"vectors-{uuid.uuid4().hex}.{enc}"
                        file_name_map[str(fname)] = new_name
                        src_vec_file = src_pool_dir / str(fname)
                        if src_vec_file.is_file():
                            _copy_or_hardlink_file(
                                src_vec_file,
                                dst_pool_dir / new_name,
                                dedup_by_hash=dedup_by_hash,
                            )
                        dst.execute(
                            "INSERT INTO files(name, encoding, rows) VALUES (?, ?, ?)",
                            (new_name, enc, rows_cnt),
                        )

                    # chunks: 1-based slot offset
                    for slot, cid, kbid, docid, loc, meta, is_del in src.execute(
                        "SELECT slot, chunk_id, kb_id, doc_id, locator, metadata, is_deleted FROM chunks ORDER BY slot ASC"
                    ):
                        dst.execute(
                            "INSERT INTO chunks(slot, chunk_id, kb_id, doc_id, locator, metadata, is_deleted) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (int(slot) + slot_offset, cid, kbid, docid, loc, meta, is_del),
                        )

                    # extents: first_slot offset by slot_offset; first_row stays 0-based!
                    for fslot, rows_cnt, frow, fname, kbid, docid in src.execute(
                        "SELECT first_slot, rows, first_row, file, kb_id, doc_id FROM extents ORDER BY first_slot ASC"
                    ):
                        dst.execute(
                            "INSERT INTO extents(first_slot, rows, first_row, file, kb_id, doc_id) VALUES (?, ?, ?, ?, ?, ?)",
                            (
                                int(fslot) + slot_offset,
                                rows_cnt,
                                frow,
                                file_name_map.get(str(fname), str(fname)),
                                kbid,
                                docid,
                            ),
                        )

                    # members: slot offset by slot_offset
                    m_cols = set(_table_columns(dst, "members"))
                    sm_cols = set(_table_columns(src, "members"))
                    has_loc = "locator" in m_cols and "locator" in sm_cols
                    if has_loc:
                        for kbid, docid, cid, slot, loc in src.execute(
                            "SELECT kb_id, doc_id, chunk_id, slot, locator FROM members"
                        ):
                            dst.execute(
                                "INSERT OR IGNORE INTO members(kb_id, doc_id, chunk_id, slot, locator) VALUES (?, ?, ?, ?, ?)",
                                (kbid, docid, cid, int(slot) + slot_offset, loc),
                            )
                    else:
                        for kbid, docid, cid, slot in src.execute(
                            "SELECT kb_id, doc_id, chunk_id, slot FROM members"
                        ):
                            dst.execute(
                                "INSERT OR IGNORE INTO members(kb_id, doc_id, chunk_id, slot) VALUES (?, ?, ?, ?)",
                                (kbid, docid, cid, int(slot) + slot_offset),
                            )

                    # member_ranges: low & high offset by slot_offset
                    for kbid, docid, low, high in src.execute(
                        "SELECT kb_id, doc_id, low, high FROM member_ranges"
                    ):
                        dst.execute(
                            "INSERT OR IGNORE INTO member_ranges(kb_id, doc_id, low, high) VALUES (?, ?, ?, ?)",
                            (kbid, docid, int(low) + slot_offset, int(high) + slot_offset),
                        )

                    # properties: sum live/appended, preserve linked=1
                    src_props = dict(src.execute("SELECT key, value FROM properties").fetchall())
                    dst_props = dict(dst.execute("SELECT key, value FROM properties").fetchall())
                    for pkey in ("live", "appended"):
                        total_val = int(dst_props.get(pkey, 0) or 0) + int(src_props.get(pkey, 0) or 0)
                        dst.execute(
                            "INSERT INTO properties(key, value) VALUES(?, ?) "
                            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                            (pkey, str(total_val)),
                        )
                    if src_props.get("linked") == "1" or dst_props.get("linked") == "1":
                        dst.execute(
                            "INSERT INTO properties(key, value) VALUES('linked', '1') "
                            "ON CONFLICT(key) DO UPDATE SET value='1'"
                        )

                    # Update sqlite_sequence for chunks
                    new_max_slot = int(
                        dst.execute("SELECT COALESCE(MAX(slot), 0) FROM chunks").fetchone()[0]
                    )
                    if _table_exists(dst, "sqlite_sequence"):
                        dst.execute("DELETE FROM sqlite_sequence WHERE name='chunks'")
                        dst.execute(
                            "INSERT INTO sqlite_sequence(name, seq) VALUES ('chunks', ?)",
                            (new_max_slot,),
                        )

                    # CRITICAL (U-23): if ivf_cutoff > 0, clear ivf_toc + ivf_* properties + unlink IVF files
                    ivf_cutoff = int(dst_props.get("ivf_cutoff", 0) or 0)
                    ivf_id = str(dst_props.get("ivf_id") or "")
                    ivf_cleared = False
                    if ivf_cutoff > 0 or ivf_id:
                        dst.execute("DELETE FROM ivf_toc")
                        dst.execute(
                            "DELETE FROM properties WHERE key IN ('ivf_id', 'ivf_cutoff', 'ivf_centers')"
                        )
                        ivf_cleared = True
                        stats["ivf_reset_pools"].append(rel_pool.as_posix())

                    stats["vector_slots_merged"] += src_count
                    dst.commit()

                if ivf_cleared:
                    for pat in ("*.centroids.f32", "*.ivf_lists.i8s"):
                        for stale_file in dst_pool_dir.glob(pat):
                            stale_file.unlink(missing_ok=True)
                # Ensure readers.sqlite3 exists
                gate_db = dst_pool_dir / "readers.sqlite3"
                if not gate_db.is_file():
                    with open_sqlite(gate_db, wal=False) as guard:
                        guard.execute("CREATE TABLE IF NOT EXISTS generation(singleton INTEGER PRIMARY KEY)")

    return stats


def merge_doc_fts_incremental(
    dst_reading_dir: Path,
    dst_user_dir: Path,
    src_user_dirs: list[Path],
    *,
    newly_merged_doc_ids: list[str],
) -> dict[str, int]:
    """Incrementally index newly merged doc_ids / materials into doc_fts.sqlite3 without rescanning default."""
    stats = {"units_indexed": 0, "chunks_indexed": 0, "annotations_indexed": 0}
    src_fts_files = [
        u / "workspace" / "reading" / "doc_fts.sqlite3"
        for u in src_user_dirs
        if (u / "workspace" / "reading" / "doc_fts.sqlite3").is_file()
    ]
    if not src_fts_files and not newly_merged_doc_ids:
        return stats

    from deeptutor.services.rag.doc_fts import DocumentFtsIndex

    dst_fts_path = dst_reading_dir / "doc_fts.sqlite3"
    fts = DocumentFtsIndex(db_path=dst_fts_path)

    # 1. Incremental material units & annotations from each source doc_fts.sqlite3
    for sfts in src_fts_files:
        with _read_only_conn(sfts) as src:
            if _table_exists(src, "fts_indexed_materials") and _table_exists(src, "doc_units_fts"):
                for mid, title, rev in src.execute(
                    "SELECT material_id, title, revision FROM fts_indexed_materials"
                ).fetchall():
                    units = [
                        (int(loc), str(body))
                        for loc, body in src.execute(
                            "SELECT locator, body FROM doc_units_fts WHERE material_id=? ORDER BY CAST(locator AS INTEGER)",
                            (mid,),
                        ).fetchall()
                    ]
                    if units:
                        stats["units_indexed"] += fts.index_material_units(
                            material_id=str(mid),
                            title=str(title or mid),
                            revision=str(rev or "1"),
                            units=units,
                        )
            if _table_exists(src, "reading_annotations_meta"):
                for eid, mid, loc, skind, quote, text in src.execute(
                    "SELECT entry_id, material_id, locator, source_kind, quote, text FROM reading_annotations_meta"
                ).fetchall():
                    if fts.upsert_annotation_entry(
                        entry_id=str(eid),
                        material_id=str(mid),
                        locator=int(loc or 0),
                        source_kind=str(skind or "annotation"),  # type: ignore[arg-type]
                        text=str(text or ""),
                        quote=str(quote or ""),
                    ):
                        stats["annotations_indexed"] += 1
            if _table_exists(src, "fts_collection_documents"):
                for kbid, docid in src.execute(
                    "SELECT kb_id, doc_id FROM fts_collection_documents"
                ).fetchall():
                    fts.attach_document(kb_id=str(kbid), doc_id=str(docid))

    # 2. Incremental chunk indexing for newly merged doc_ids from doc_catalog.sqlite3
    doc_cat = dst_user_dir / "doc_hub" / "doc_catalog.sqlite3"
    if newly_merged_doc_ids and doc_cat.is_file():
        with _read_only_conn(doc_cat) as cat:
            for doc_id in sorted(set(newly_merged_doc_ids)):
                doc_row = cat.execute(
                    "SELECT active_rev FROM documents WHERE doc_id=?", (doc_id,)
                ).fetchone()
                if doc_row is None:
                    continue
                rev = str(doc_row[0])
                kb_rows = cat.execute(
                    "SELECT collection_id FROM collection_documents WHERE collection_kind='kb' AND doc_id=?",
                    (doc_id,),
                ).fetchall()
                if not kb_rows:
                    continue
                chunks = [
                    (str(cid), max(1, int(loc)), str(txt))
                    for cid, loc, txt in cat.execute(
                        "SELECT chunk_id, locator, text FROM ir_chunks WHERE doc_id=? AND rev=? ORDER BY locator ASC",
                        (doc_id, int(rev)),
                    ).fetchall()
                ]
                for (kbid,) in kb_rows:
                    if chunks:
                        stats["chunks_indexed"] += fts.replace_chunks(
                            kb_id=str(kbid),
                            doc_id=doc_id,
                            revision=rev,
                            chunks=chunks,
                        )
                    else:
                        fts.attach_document(kb_id=str(kbid), doc_id=doc_id)

    return stats


def merge_knowledge_bases(
    data_dir: Path,
    ws_roots: list[Path],
    *,
    dedup_by_hash: dict[str, Path] | None = None,
) -> dict[str, Any]:
    """Merge .deeptutor/data/knowledge_bases/ + kb_config.json with same-volume SHA-256 hardlink dedup."""
    dst_kb_root = data_dir / "knowledge_bases"
    dst_cfg_path = dst_kb_root / "kb_config.json"
    summary: dict[str, Any] = {"added_kbs": [], "hardlink_savings_bytes": 0}

    # Pre-seed dedup map from existing dst knowledge_bases/ and doc_hub/blobs/
    hash_map = dedup_by_hash if dedup_by_hash is not None else {}
    for seed_dir in (dst_kb_root, data_dir / "user" / "doc_hub" / "blobs"):
        if not seed_dir.is_dir():
            continue
        for root_d, _dirs, files in os.walk(seed_dir, followlinks=False):
            for fname in files:
                fp = Path(root_d) / fname
                if _is_linklike(fp) or not fp.is_file():
                    continue
                if seed_dir.name == "blobs" and len(fname) == 64:
                    hash_map.setdefault(fname, fp)
                elif fp.suffix.lower() in {".pdf", ".epub"} and fp.stat().st_size >= 65536:
                    hash_map.setdefault(_sha256_file(fp), fp)

    if dst_cfg_path.is_file():
        dst_cfg = json.loads(dst_cfg_path.read_text(encoding="utf-8"))
    else:
        dst_cfg = {"knowledge_bases": {}}
    if not isinstance(dst_cfg.get("knowledge_bases"), dict):
        dst_cfg["knowledge_bases"] = {}

    cfg_modified = False
    for ws_root in ws_roots:
        src_kb_root = ws_root / ".deeptutor" / "data" / "knowledge_bases"
        if not src_kb_root.is_dir():
            continue
        src_cfg_path = src_kb_root / "kb_config.json"
        if src_cfg_path.is_file():
            src_cfg = json.loads(src_cfg_path.read_text(encoding="utf-8"))
            src_kbs = src_cfg.get("knowledge_bases") or {}
        else:
            src_kbs = {}

        for kb_name, kb_meta in src_kbs.items():
            if kb_name not in dst_cfg["knowledge_bases"]:
                entry = json.loads(json.dumps(kb_meta))
                ext = entry.get("external_path")
                if isinstance(ext, str) and ext:
                    try:
                        if Path(ext).resolve().is_relative_to(ws_root.resolve()):
                            entry.pop("external_path", None)
                    except OSError:
                        pass
                dst_cfg["knowledge_bases"][kb_name] = entry
                summary["added_kbs"].append(kb_name)
                cfg_modified = True

        for item in sorted(src_kb_root.iterdir()):
            if not item.is_dir() or _is_linklike(item):
                continue
            dst_kb_dir = _safe_rel_path(dst_kb_root, item.name)
            for root_d, _dirs, files in os.walk(item, followlinks=False):
                rel_d = Path(root_d).relative_to(src_kb_root)
                for fname in files:
                    if fname.endswith(".lock"):
                        continue
                    sf = _safe_rel_path(src_kb_root, rel_d / fname)
                    df = _safe_rel_path(dst_kb_root, rel_d / fname)
                    _, saved = _copy_or_hardlink_file(sf, df, dedup_by_hash=hash_map)
                    summary["hardlink_savings_bytes"] += saved

    if cfg_modified:
        _atomic_write_json(dst_cfg_path, dst_cfg)
    return summary


# --------------------------------------------------------------------------- #
# Physical Assets: Attachments, Presentations, Outputs, Notebooks, Wiki
# --------------------------------------------------------------------------- #


def merge_workspace_files_and_presentations(
    data_dir: Path,
    ws_rows: list[dict[str, Any]],
    *,
    general_ws_id: str,
    uri_rewriter: Callable[[str], str],
    dedup_by_hash: dict[str, Path] | None = None,
) -> dict[str, int]:
    stats = {"attachments_copied": 0, "presentations_migrated": 0, "other_files_copied": 0}
    default_user_dir = data_dir / "user"
    general_root = default_user_dir / "workspaces" / general_ws_id
    dst_att_root = general_root / "chat" / "attachments"
    dst_pres_root = default_user_dir / ".runtime" / "workspace_presentations" / general_ws_id

    for row in ws_rows:
        ws_id = str(row["workspace_id"])
        ws_root = Path(str(row["path"]))
        if not ws_root.is_dir():
            continue

        # 1. Chat attachments: <ws>/chat/attachments/<sid>/<att_id>_<filename>
        src_att_root = ws_root / "chat" / "attachments"
        if src_att_root.is_dir():
            for root_d, _dirs, files in os.walk(src_att_root, followlinks=False):
                rel_d = Path(root_d).relative_to(src_att_root)
                for fname in files:
                    sf = _safe_rel_path(src_att_root, rel_d / fname)
                    df = _safe_rel_path(dst_att_root, rel_d / fname)
                    if not df.exists():
                        _copy_or_hardlink_file(sf, df, dedup_by_hash=dedup_by_hash)
                        stats["attachments_copied"] += 1

        # 2. Outputs: <ws>/outputs/ -> <general>/outputs/
        src_out_root = ws_root / "outputs"
        dst_out_root = general_root / "outputs"
        if src_out_root.is_dir():
            for root_d, _dirs, files in os.walk(src_out_root, followlinks=False):
                rel_d = Path(root_d).relative_to(src_out_root)
                for fname in files:
                    sf = _safe_rel_path(src_out_root, rel_d / fname)
                    df = _safe_rel_path(dst_out_root, rel_d / fname)
                    if not df.exists():
                        _copy_or_hardlink_file(sf, df, dedup_by_hash=dedup_by_hash)
                        stats["other_files_copied"] += 1

        # 3. Presentations: check both ws-local and account .runtime locations
        pres_sources = [
            ws_root / ".deeptutor" / "data" / "user" / "workspace" / "workspace_presentations" / ws_id,
            default_user_dir / ".runtime" / "workspace_presentations" / ws_id,
        ]
        for spres in pres_sources:
            if not spres.is_dir():
                continue
            s_blobs = spres / "blobs"
            if s_blobs.is_dir():
                for blob in s_blobs.iterdir():
                    if blob.is_file() and not _is_linklike(blob):
                        d_blob = _safe_rel_path(dst_pres_root, Path("blobs") / blob.name)
                        _copy_or_hardlink_file(
                            blob, d_blob, dedup_by_hash=dedup_by_hash,
                            sha_hex=blob.name if len(blob.name) == 64 else None,
                        )
            s_items = spres / "items"
            if s_items.is_dir():
                (dst_pres_root / "items").mkdir(parents=True, exist_ok=True)
                for item_file in s_items.glob("*.json"):
                    if _is_linklike(item_file) or not item_file.is_file():
                        continue
                    try:
                        payload = json.loads(item_file.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        continue
                    if not isinstance(payload, dict):
                        continue
                    payload["workspace_id"] = general_ws_id
                    payload["data_workspace_id"] = ""
                    if isinstance(payload.get("url"), str):
                        payload["url"] = uri_rewriter(payload["url"])
                    d_item = _safe_rel_path(dst_pres_root, Path("items") / item_file.name)
                    if not d_item.exists():
                        _atomic_write_json(d_item, payload)
                        stats["presentations_migrated"] += 1

        # 4. Other workspace folders: notebook, co-writer, wiki, book, asset_studio, personas
        src_ws_feat = ws_root / ".deeptutor" / "data" / "user" / "workspace"
        dst_ws_feat = default_user_dir / "workspace"
        for feat_dir in ("notebook", "co-writer", "wiki", "book", "asset_studio", "personas"):
            s_fdir = src_ws_feat / feat_dir
            d_fdir = dst_ws_feat / feat_dir
            if not s_fdir.is_dir():
                continue
            for root_d, _dirs, files in os.walk(s_fdir, followlinks=False):
                rel_d = Path(root_d).relative_to(s_fdir)
                for fname in files:
                    if fname.endswith((".sqlite3", ".sqlite3-wal", ".sqlite3-shm", ".lock")):
                        continue
                    sf = _safe_rel_path(s_fdir, rel_d / fname)
                    df = _safe_rel_path(d_fdir, rel_d / fname)
                    if feat_dir == "notebook" and fname == "notebooks_index.json" and df.is_file():
                        try:
                            s_idx = json.loads(sf.read_text(encoding="utf-8"))
                            d_idx = json.loads(df.read_text(encoding="utf-8"))
                            if isinstance(d_idx, dict) and isinstance(s_idx, dict):
                                merged_idx = {**s_idx, **d_idx}
                                if isinstance(d_idx.get("notebooks"), list) and isinstance(s_idx.get("notebooks"), list):
                                    seen_n = {n.get("id") for n in d_idx["notebooks"] if isinstance(n, dict)}
                                    merged_list = list(d_idx["notebooks"])
                                    for n in s_idx["notebooks"]:
                                        if isinstance(n, dict) and n.get("id") not in seen_n:
                                            merged_list.append(n)
                                    merged_idx["notebooks"] = merged_list
                                _atomic_write_json(df, merged_idx)
                        except (OSError, ValueError):
                            pass
                        continue
                    if not df.exists():
                        _copy_or_hardlink_file(sf, df, dedup_by_hash=dedup_by_hash)
                        stats["other_files_copied"] += 1

    return stats


# --------------------------------------------------------------------------- #
# Dry-Run Inspection, Orphan Output Detection, Apply & Rollback
# --------------------------------------------------------------------------- #


def _find_orphan_outputs(
    data_dir: Path, general_ws_id: str
) -> list[dict[str, Any]]:
    """Find turn output dirs under general_ws/outputs/chat/<sid>/ whose sid is absent from all sessions."""
    general_chat_out = data_dir / "user" / "workspaces" / general_ws_id / "outputs" / "chat"
    if not general_chat_out.is_dir():
        return []
    known_sids: set[str] = set()
    db_list = [data_dir / "user" / "chat_history.db"]
    users_dir = data_dir / "users"
    if users_dir.is_dir():
        db_list.extend(users_dir.glob("*/user/chat_history.db"))
    for dbp in db_list:
        if not dbp.is_file():
            continue
        try:
            with _read_only_conn(dbp) as ro:
                if _table_exists(ro, "sessions"):
                    for (sid,) in ro.execute("SELECT id FROM sessions"):
                        known_sids.add(str(sid))
        except sqlite3.Error:
            pass

    orphans: list[dict[str, Any]] = []
    for entry in sorted(general_chat_out.iterdir()):
        if not entry.is_dir() or _is_linklike(entry):
            continue
        if entry.name not in known_sids:
            orphans.append(
                {
                    "session_id": entry.name,
                    "path": str(entry),
                    "bytes": _dir_size_bytes(entry),
                }
            )
    return orphans


def run_dry_run(home: Path, *, prune_orphan_outputs: bool = False) -> dict[str, Any]:
    """Strictly read-only preflight inspection (zero writes, mode=ro + query_only=ON)."""
    data_dir = Path(home) / "data"
    cat = _inspect_catalog(data_dir)
    merged_rows = cat["merged"]
    preserved_rows = cat["preserved"]
    general_ws_id = cat["general_workspace_id"]

    per_workspace: list[dict[str, Any]] = []
    total_tables_rows: dict[str, int] = {}
    mastery_by_subj: dict[str, list[dict[str, Any]]] = {}

    # Inspect default mastery
    default_mastery = data_dir / "user" / "workspace" / "learning" / "mastery" / "mastery.sqlite3"
    if default_mastery.is_file():
        with _read_only_conn(default_mastery) as ro:
            if _table_exists(ro, "mastery_paths"):
                for pid, sjson, rev, upd in ro.execute(
                    "SELECT path_id, state_json, revision, updated_at FROM mastery_paths"
                ):
                    st = json.loads(sjson)
                    subj = str(st.get("atlas_subject_id") or "").strip()
                    if subj:
                        mastery_by_subj.setdefault(subj, []).append(
                            {"source": "default", "path_id": pid, "revision": rev, "updated_at": upd}
                        )

    # Dedup byte savings estimator (read-only)
    seen_hashes: dict[str, int] = {}
    for seed_dir in (data_dir / "knowledge_bases", data_dir / "user" / "doc_hub" / "blobs"):
        if seed_dir.is_dir():
            for root_d, _dirs, files in os.walk(seed_dir, followlinks=False):
                for fname in files:
                    fp = Path(root_d) / fname
                    if fp.is_file() and not _is_linklike(fp) and fp.stat().st_size >= 65536:
                        seen_hashes.setdefault(_sha256_file(fp), fp.stat().st_size)

    dedup_savings = 0
    doc_hub_docs = 0
    vector_pools_count = 0
    kb_merges: list[str] = []

    default_kb_names: set[str] = set()
    default_kb_cfg = data_dir / "knowledge_bases" / "kb_config.json"
    if default_kb_cfg.is_file():
        try:
            default_kb_names = set(
                (json.loads(default_kb_cfg.read_text(encoding="utf-8")).get("knowledge_bases") or {}).keys()
            )
        except (OSError, ValueError):
            pass

    for row in merged_rows:
        ws_id = str(row["workspace_id"])
        ws_root = Path(str(row["path"]))
        ws_info: dict[str, Any] = {
            "workspace_id": ws_id,
            "display_name": row.get("display_name", ""),
            "subject_id": row.get("subject_id", ""),
            "path": str(ws_root),
            "size_bytes": _dir_size_bytes(ws_root),
            "tables": {},
        }
        chat_db = ws_root / ".deeptutor" / "data" / "user" / "chat_history.db"
        if chat_db.is_file():
            with _read_only_conn(chat_db) as ro:
                tables = [
                    str(r[0])
                    for r in ro.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                    )
                ]
                for tbl in tables:
                    cnt = int(ro.execute(f"SELECT COUNT(*) FROM {_quote(tbl)}").fetchone()[0])  # nosec B608
                    ws_info["tables"][tbl] = cnt
                    total_tables_rows[tbl] = total_tables_rows.get(tbl, 0) + cnt
        m_db = ws_root / ".deeptutor" / "data" / "user" / "workspace" / "learning" / "mastery" / "mastery.sqlite3"
        if m_db.is_file():
            with _read_only_conn(m_db) as ro:
                if _table_exists(ro, "mastery_paths"):
                    for pid, sjson, rev, upd in ro.execute(
                        "SELECT path_id, state_json, revision, updated_at FROM mastery_paths"
                    ):
                        st = json.loads(sjson)
                        subj = str(st.get("atlas_subject_id") or "").strip()
                        if subj:
                            mastery_by_subj.setdefault(subj, []).append(
                                {"source": ws_id, "path_id": pid, "revision": rev, "updated_at": upd}
                            )
        dcat = ws_root / ".deeptutor" / "data" / "user" / "doc_hub" / "doc_catalog.sqlite3"
        if dcat.is_file():
            with _read_only_conn(dcat) as ro:
                if _table_exists(ro, "documents"):
                    doc_hub_docs += int(ro.execute("SELECT COUNT(*) FROM documents").fetchone()[0])
        vdir = ws_root / ".deeptutor" / "data" / "user" / "doc_hub" / "vectors"
        if vdir.is_dir():
            vector_pools_count += len(list(vdir.rglob("vector_meta.sqlite3")))
        ws_kb_cfg = ws_root / ".deeptutor" / "data" / "knowledge_bases" / "kb_config.json"
        if ws_kb_cfg.is_file():
            try:
                kbs = (json.loads(ws_kb_cfg.read_text(encoding="utf-8")).get("knowledge_bases") or {}).keys()
                for k in kbs:
                    if k not in default_kb_names and k not in kb_merges:
                        kb_merges.append(k)
            except (OSError, ValueError):
                pass
        for check_dir in (
            ws_root / ".deeptutor" / "data" / "knowledge_bases",
            ws_root / ".deeptutor" / "data" / "user" / "doc_hub" / "blobs",
        ):
            if check_dir.is_dir():
                for root_d, _dirs, files in os.walk(check_dir, followlinks=False):
                    for fname in files:
                        fp = Path(root_d) / fname
                        if fp.is_file() and not _is_linklike(fp) and fp.stat().st_size >= 65536:
                            dig = _sha256_file(fp)
                            if dig in seen_hashes:
                                dedup_savings += fp.stat().st_size
                            else:
                                seen_hashes[dig] = fp.stat().st_size
        per_workspace.append(ws_info)

    mastery_conflicts = {
        subj: grp for subj, grp in mastery_by_subj.items() if len({g["path_id"] for g in grp}) > 1
    }

    # Check broken links read-only on default chat_history.db
    default_chat = data_dir / "user" / "chat_history.db"
    default_broken: list[dict[str, str]] = []
    if default_chat.is_file():
        with _read_only_conn(default_chat) as ro:
            default_broken = _verify_broken_links_in_db(
                ro,
                general_root=data_dir / "user" / "workspaces" / general_ws_id,
                default_user_dir=data_dir / "user",
                merged_ws_ids=set(),
                general_ws_id=general_ws_id,
            )

    # Read-only recommendations for data/users/* and empty data/chat_history.db (U-30)
    cleanup_suggestions: list[dict[str, Any]] = []
    users_dir = data_dir / "users"
    if users_dir.is_dir():
        for udir in sorted(users_dir.iterdir()):
            if udir.is_dir() and not _is_linklike(udir):
                cleanup_suggestions.append(
                    {
                        "path": str(udir),
                        "kind": "legacy_user_directory",
                        "size_bytes": _dir_size_bytes(udir),
                        "action": "read_only_review_never_auto_merge",
                    }
                )
    root_chat = data_dir / "chat_history.db"
    if root_chat.is_file():
        with _read_only_conn(root_chat) as ro:
            tcnt = int(
                ro.execute(
                    "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchone()[0]
            )
        cleanup_suggestions.append(
            {
                "path": str(root_chat),
                "kind": "legacy_root_chat_history_db",
                "size_bytes": root_chat.stat().st_size,
                "table_count": tcnt,
                "action": "read_only_review_never_auto_merge",
            }
        )

    orphans = _find_orphan_outputs(data_dir, general_ws_id)
    report: dict[str, Any] = {
        "mode": "dry_run",
        "home": str(home),
        "general_workspace_id": general_ws_id,
        "workspaces_to_merge": per_workspace,
        "preserved_builtin_workspaces": [
            {
                "workspace_id": r.get("workspace_id"),
                "kind": r.get("kind"),
                "display_name": r.get("display_name"),
                "path": r.get("path"),
            }
            for r in preserved_rows
        ],
        "per_table_row_counts": total_tables_rows,
        "mastery_conflicts": mastery_conflicts,
        "doc_hub_docs": doc_hub_docs,
        "vector_pools": vector_pools_count,
        "kb_merges": kb_merges,
        "dedup_hardlink_savings_bytes": dedup_savings,
        "broken_links": len(default_broken),
        "orphan_outputs": {
            "count": len(orphans),
            "bytes": sum(o["bytes"] for o in orphans),
            "items": orphans,
            "would_prune": bool(prune_orphan_outputs),
        },
        "cleanup_recommendations": cleanup_suggestions,
    }
    return report


def _collect_pre_merge_targets(data_dir: Path) -> list[Path]:
    targets = [
        data_dir / "user" / "chat_history.db",
        data_dir / "user" / "workspace" / "learning" / "mastery" / "mastery.sqlite3",
        data_dir / "user" / "workspace" / "reading" / "_catalog.sqlite3",
        data_dir / "user" / "workspace" / "reading" / "ai_artifact_cache.sqlite3",
        data_dir / "user" / "workspace" / "reading" / "doc_fts.sqlite3",
        data_dir / "user" / "workspace" / "reading" / "reading_fts.sqlite3",
        data_dir / "user" / "workspace" / "notebook" / "notebooks_index.json",
        data_dir / "user" / "doc_hub" / "doc_catalog.sqlite3",
        data_dir / "user" / "doc_hub" / "vector_pools.sqlite3",
        data_dir / "knowledge_bases" / "kb_config.json",
        data_dir / "user" / ".runtime" / "workspaces.sqlite3",
        data_dir / "user" / ".runtime" / "workspace_migration_aliases.json",
    ]
    vec_root = data_dir / "user" / "doc_hub" / "vectors"
    if vec_root.is_dir():
        for pat in ("vector_meta.sqlite3", "readers.sqlite3", "*.centroids.f32", "*.ivf_lists.i8s"):
            targets.extend(sorted(vec_root.rglob(pat)))
    return [t for t in targets if t.is_file()]


def run_apply(home: Path, *, prune_orphan_outputs: bool = False) -> dict[str, Any]:
    """Execute the 6-step transactional workspace merge."""
    home = Path(home).resolve()
    data_dir = home / "data"
    ensure_private_directory(data_dir / "user")
    lock_file = data_dir / "user" / ".unify-migration.lock"

    # Step 1: Drain SQLite pool, acquire lock, verify no active writers.
    checkpoint_and_close_sqlite_pool()
    with _exclusive_migration_lock(lock_file):
        cat = _inspect_catalog(data_dir)
        ws_rows = cat["merged"]
        general_ws_id = cat["general_workspace_id"]
        _check_active_writers(home, data_dir, ws_rows)

        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        archive_base = data_dir / "user" / "workspaces_archive"
        archive_dir = archive_base / ts
        if archive_dir.exists():
            ts = f"{ts}-{os.getpid()}-{uuid.uuid4().hex[:4]}"
            archive_dir = archive_base / ts

        if not ws_rows:
            pruned: list[dict[str, Any]] = []
            if prune_orphan_outputs:
                orphans = _find_orphan_outputs(data_dir, general_ws_id)
                if orphans:
                    ensure_private_directory(archive_dir / "orphan_outputs" / "chat")
                    for o in orphans:
                        src_o = Path(o["path"])
                        dst_o = archive_dir / "orphan_outputs" / "chat" / src_o.name
                        _safe_move_dir(src_o, dst_o)
                        pruned.append(o)
            return {
                "mode": "apply",
                "status": "already_unified",
                "timestamp": ts,
                "general_workspace_id": general_ws_id,
                "workspaces_merged": [],
                "pruned_orphan_outputs": pruned,
                "broken_links": 0,
            }

        # Step 2: Pre-merge snapshot + SHA-256 manifest.json
        pre_dir = archive_dir / "default_pre_merge"
        ensure_private_directory(pre_dir)
        pre_targets = _collect_pre_merge_targets(data_dir)
        pre_manifest_entries: list[dict[str, Any]] = []
        for src_file in pre_targets:
            rel = src_file.relative_to(data_dir)
            dst_snap = pre_dir / rel
            dst_snap.parent.mkdir(parents=True, exist_ok=True)
            with src_file.open("rb") as fh:
                is_sqlite = fh.read(16) == b"SQLite format 3\x00"
            if is_sqlite:
                _snapshot_sqlite(src_file, dst_snap)
            else:
                shutil.copy2(src_file, dst_snap)
            pre_manifest_entries.append(
                {
                    "rel": rel.as_posix(),
                    "sha256": _sha256_file(dst_snap),
                    "size": dst_snap.stat().st_size,
                    "is_sqlite": is_sqlite,
                }
            )

        manifest: dict[str, Any] = {
            "schema_version": 1,
            "timestamp": ts,
            "home": str(home),
            "general_workspace_id": general_ws_id,
            "default_pre_merge": pre_manifest_entries,
            "merged_workspaces": [],
            "created_kbs": [],
        }
        _atomic_write_json(archive_dir / "manifest.json", manifest)

        # Step 3: Merge secondary stores, assets, and chat_history.db
        merged_ws_ids = [str(r["workspace_id"]) for r in ws_rows]
        uri_rewriter = build_uri_rewriter(merged_ws_ids, general_ws_id)
        ws_roots = [Path(str(r["path"])) for r in ws_rows if Path(str(r["path"])).is_dir()]
        dedup_hash_map: dict[str, Path] = {}

        kb_summary = merge_knowledge_bases(data_dir, ws_roots, dedup_by_hash=dedup_hash_map)
        manifest["created_kbs"] = kb_summary["added_kbs"]

        src_user_dirs = [r / ".deeptutor" / "data" / "user" for r in ws_roots]
        doc_summary = merge_doc_hub_and_vectors(
            data_dir / "user", src_user_dirs, dedup_by_hash=dedup_hash_map
        )
        reading_summary = merge_reading_and_caches(
            data_dir / "user" / "workspace" / "reading",
            [u / "workspace" / "reading" for u in src_user_dirs],
            dedup_by_hash=dedup_hash_map,
        )
        fts_summary = merge_doc_fts_incremental(
            data_dir / "user" / "workspace" / "reading",
            data_dir / "user",
            src_user_dirs,
            newly_merged_doc_ids=doc_summary["new_doc_ids"],
        )
        mastery_dbs = [
            (
                str(r["workspace_id"]),
                Path(str(r["path"]))
                / ".deeptutor"
                / "data"
                / "user"
                / "workspace"
                / "learning"
                / "mastery"
                / "mastery.sqlite3",
            )
            for r in ws_rows
        ]
        path_id_map, mastery_summary = merge_mastery_dbs(
            data_dir / "user" / "workspace" / "learning" / "mastery" / "mastery.sqlite3",
            mastery_dbs,
        )
        file_summary = merge_workspace_files_and_presentations(
            data_dir,
            ws_rows,
            general_ws_id=general_ws_id,
            uri_rewriter=uri_rewriter,
            dedup_by_hash=dedup_hash_map,
        )

        dst_chat = data_dir / "user" / "chat_history.db"
        receipts: list[dict[str, Any]] = []
        for row in ws_rows:
            ws_id = str(row["workspace_id"])
            ws_subj = str(row.get("subject_id") or "")
            src_chat = Path(str(row["path"])) / ".deeptutor" / "data" / "user" / "chat_history.db"
            rec = merge_chat_db(
                dst_chat,
                src_chat,
                ws_id=ws_id,
                ws_subject_id=ws_subj,
                path_id_map=path_id_map,
                uri_rewriter=uri_rewriter,
            )
            receipts.append(rec.to_dict())

        default_rewrites = _rewrite_default_chat_db_paths_and_uris(
            dst_chat,
            path_id_map=path_id_map,
            uri_rewriter=uri_rewriter,
            merged_ws_ids=set(merged_ws_ids),
        )

        # Verify broken_links == 0 across merged chat_history.db
        if dst_chat.is_file():
            with _read_only_conn(dst_chat) as ro:
                broken = _verify_broken_links_in_db(
                    ro,
                    general_root=data_dir / "user" / "workspaces" / general_ws_id,
                    default_user_dir=data_dir / "user",
                    merged_ws_ids=set(merged_ws_ids),
                    general_ws_id=general_ws_id,
                )
            if broken:
                raise MigrationVerificationError(
                    f"Broken links detected after merge ({len(broken)}): {broken[:3]}"
                )

        # Step 4: Drain pool & atomically move merged ws_* directories to workspaces_archive/<ts>/
        checkpoint_and_close_sqlite_pool()
        managed_ws_dir = (data_dir / "user" / "workspaces").resolve()
        archived_ws_records: list[dict[str, Any]] = []
        for row in ws_rows:
            ws_id = str(row["workspace_id"])
            src_ws = Path(str(row["path"]))
            dst_arch = archive_dir / ws_id
            managed = False
            if src_ws.exists():
                is_managed = src_ws.resolve().parent == managed_ws_dir
                managed = is_managed
                if is_managed:
                    _safe_move_dir(src_ws, dst_arch)
                elif (src_ws / ".deeptutor").is_dir():
                    _safe_move_dir(src_ws / ".deeptutor", dst_arch / ".deeptutor")
            archived_ws_records.append(
                {
                    "workspace_id": ws_id,
                    "display_name": row.get("display_name", ""),
                    "subject_id": row.get("subject_id", ""),
                    "src_path": str(src_ws),
                    "managed": managed,
                    "archive_rel": ws_id,
                    "row_payload": row,
                }
            )
        manifest["merged_workspaces"] = archived_ws_records
        _atomic_write_json(archive_dir / "manifest.json", manifest)

        # Step 5: Remove merged rows from workspaces table, write metadata["unified_merge_history"],
        # write workspace_migration_aliases.json, write unify_workspace_epoch in workspace_preferences.
        catalog_path = data_dir / "user" / ".runtime" / "workspaces.sqlite3"
        if catalog_path.is_file():
            with open_sqlite(catalog_path, timeout=30.0) as cat_conn:
                cat_conn.execute("BEGIN IMMEDIATE")
                for ws_id in merged_ws_ids:
                    cat_conn.execute("DELETE FROM workspaces WHERE id = ?", (ws_id,))
                cat_conn.execute(
                    "CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
                )
                hist_row = cat_conn.execute(
                    "SELECT value FROM metadata WHERE key = 'unified_merge_history'"
                ).fetchone()
                history = json.loads(hist_row[0]) if hist_row and hist_row[0] else []
                if not isinstance(history, list):
                    history = []
                history.append(
                    {
                        "timestamp": ts,
                        "merged_at": datetime.now(timezone.utc).isoformat(),
                        "general_workspace_id": general_ws_id,
                        "merged_workspace_ids": merged_ws_ids,
                        "archive_dir": str(archive_dir),
                    }
                )
                cat_conn.execute(
                    "INSERT INTO metadata(key, value) VALUES('unified_merge_history', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (json.dumps(history, ensure_ascii=False),),
                )
                cat_conn.commit()

        alias_path = data_dir / "user" / ".runtime" / "workspace_migration_aliases.json"
        existing_aliases: dict[str, str] = {}
        if alias_path.is_file():
            try:
                old_a = json.loads(alias_path.read_text(encoding="utf-8"))
                if isinstance(old_a, dict) and isinstance(old_a.get("aliases"), dict):
                    existing_aliases = {str(k): str(v) for k, v in old_a["aliases"].items()}
            except (OSError, ValueError):
                pass
        for ws_id in merged_ws_ids:
            existing_aliases[ws_id] = general_ws_id
        _atomic_write_json(
            alias_path,
            {
                "schema_version": 1,
                "general_workspace_id": general_ws_id,
                "aliases": existing_aliases,
            },
        )

        # Write unify_workspace_epoch in workspace_preferences for WebDAV v3
        if dst_chat.is_file():
            epoch_payload = json.dumps(
                {
                    "epoch_id": str(uuid.uuid4()),
                    "timestamp": ts,
                    "merged_at": time.time(),
                    "archived_workspace_ids": merged_ws_ids,
                },
                ensure_ascii=False,
            )
            with open_sqlite(dst_chat, timeout=30.0) as dst:
                from deeptutor.services.cognition.preferences import _ensure as ensure_workspace_preferences

                dst.execute("BEGIN IMMEDIATE")
                ensure_workspace_preferences(dst)
                user_ids: set[str] = {"local"}
                if _table_exists(dst, "cognitive_evidence_log"):
                    for (uid,) in dst.execute("SELECT DISTINCT user_id FROM cognitive_evidence_log"):
                        if uid:
                            user_ids.add(str(uid))
                if _table_exists(dst, "workspace_preferences"):
                    for (uid,) in dst.execute("SELECT DISTINCT user_id FROM workspace_preferences"):
                        if uid:
                            user_ids.add(str(uid))
                for uid in sorted(user_ids):
                    dst.execute(
                        "INSERT INTO workspace_preferences(user_id, workspace_id, key, value_json) "
                        "VALUES (?, 'default', 'unify_workspace_epoch', ?) "
                        "ON CONFLICT(user_id, workspace_id, key) DO UPDATE SET value_json=excluded.value_json",
                        (uid, epoch_payload),
                    )
                dst.commit()

        # Step 6: Optional --prune-orphan-outputs
        pruned_orphans: list[dict[str, Any]] = []
        if prune_orphan_outputs:
            orphans = _find_orphan_outputs(data_dir, general_ws_id)
            if orphans:
                ensure_private_directory(archive_dir / "orphan_outputs" / "chat")
                for o in orphans:
                    src_o = Path(o["path"])
                    dst_o = archive_dir / "orphan_outputs" / "chat" / src_o.name
                    _safe_move_dir(src_o, dst_o)
                    pruned_orphans.append(o)

        checkpoint_and_close_sqlite_pool()

    return {
        "mode": "apply",
        "status": "merged",
        "timestamp": ts,
        "archive_dir": str(archive_dir),
        "general_workspace_id": general_ws_id,
        "workspaces_merged": merged_ws_ids,
        "receipts": receipts,
        "default_rewrites": default_rewrites,
        "mastery": mastery_summary,
        "reading": reading_summary,
        "doc_hub": doc_summary,
        "doc_fts": fts_summary,
        "knowledge_bases": kb_summary,
        "files_and_presentations": file_summary,
        "pruned_orphan_outputs": pruned_orphans,
        "broken_links": 0,
    }


def run_rollback(home: Path, ts: str) -> dict[str, Any]:
    """Verify SHA-256 digests and atomically roll back a unified workspace merge by timestamp."""
    if not ts or not _SAFE_TS_RE.fullmatch(ts) or ".." in ts:
        raise MigrationVerificationError(f"Invalid rollback timestamp: {ts!r}")
    home = Path(home).resolve()
    data_dir = home / "data"
    archive_dir = data_dir / "user" / "workspaces_archive" / ts
    if not archive_dir.is_dir():
        raise MigrationVerificationError(f"Rollback archive not found: {archive_dir}")
    manifest_path = archive_dir / "manifest.json"
    if not manifest_path.is_file():
        raise MigrationVerificationError(f"Rollback manifest missing: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    # 1. Verify SHA-256 of every pre-merge snapshot BEFORE touching live data
    pre_dir = archive_dir / "default_pre_merge"
    entries = manifest.get("default_pre_merge") or []
    for entry in entries:
        rel = Path(entry["rel"])
        snap_file = _safe_rel_path(pre_dir, rel)
        if not snap_file.is_file():
            raise MigrationVerificationError(f"Missing pre-merge snapshot file: {snap_file}")
        actual_sha = _sha256_file(snap_file)
        if actual_sha != entry["sha256"]:
            raise MigrationVerificationError(
                f"SHA-256 mismatch on rollback snapshot {rel}: expected {entry['sha256']}, got {actual_sha}"
            )

    checkpoint_and_close_sqlite_pool()
    lock_file = data_dir / "user" / ".unify-migration.lock"
    with _exclusive_migration_lock(lock_file):
        _check_active_writers(home, data_dir, [])
        checkpoint_and_close_sqlite_pool()

        # 2. Restore default_pre_merge files
        had_aliases = False
        for entry in entries:
            rel = Path(entry["rel"])
            if rel.as_posix() == "user/.runtime/workspace_migration_aliases.json":
                had_aliases = True
            snap_file = _safe_rel_path(pre_dir, rel)
            live_target = _safe_rel_path(data_dir, rel)
            live_target.parent.mkdir(parents=True, exist_ok=True)
            if entry.get("is_sqlite"):
                _remove_sqlite_sidecars(live_target)
            fd, tmp_name = tempfile.mkstemp(dir=live_target.parent, prefix=".rb-", suffix=".tmp")
            os.close(fd)
            tmp = Path(tmp_name)
            try:
                shutil.copy2(snap_file, tmp)
                os.replace(tmp, live_target)
            finally:
                tmp.unlink(missing_ok=True)

        if not had_aliases:
            (data_dir / "user" / ".runtime" / "workspace_migration_aliases.json").unlink(
                missing_ok=True
            )

        # 3. Move archived ws_* directories back
        restored_ws: list[str] = []
        for ws_rec in manifest.get("merged_workspaces") or []:
            ws_id = str(ws_rec["workspace_id"])
            arch_ws = archive_dir / str(ws_rec.get("archive_rel") or ws_id)
            orig_path = Path(str(ws_rec["src_path"]))
            if ws_rec.get("managed", True):
                if arch_ws.is_dir() and not orig_path.exists():
                    _safe_move_dir(arch_ws, orig_path)
                    restored_ws.append(ws_id)
            else:
                if (arch_ws / ".deeptutor").is_dir() and not (orig_path / ".deeptutor").exists():
                    _safe_move_dir(arch_ws / ".deeptutor", orig_path / ".deeptutor")
                    restored_ws.append(ws_id)

        # 4. Restore orphan outputs if any were pruned in this ts
        orphan_chat = archive_dir / "orphan_outputs" / "chat"
        if orphan_chat.is_dir():
            gen_id = str(manifest.get("general_workspace_id") or "")
            if gen_id:
                gen_chat_out = data_dir / "user" / "workspaces" / gen_id / "outputs" / "chat"
                for sid_dir in sorted(orphan_chat.iterdir()):
                    if sid_dir.is_dir() and not (gen_chat_out / sid_dir.name).exists():
                        _safe_move_dir(sid_dir, gen_chat_out / sid_dir.name)

        checkpoint_and_close_sqlite_pool()

    return {
        "mode": "rollback",
        "status": "rolled_back",
        "timestamp": ts,
        "restored_files": len(entries),
        "restored_workspaces": restored_ws,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Lucern single-workspace unify migrator (dry-run / apply / rollback)"
    )
    parser.add_argument(
        "--home",
        default=os.environ.get("DEEPTUTOR_HOME") or str(get_runtime_home()),
        help="Path to DEEPTUTOR_HOME",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Read-only preflight report (default)")
    mode.add_argument("--apply", action="store_true", help="Execute transactional workspace merge")
    mode.add_argument("--rollback", metavar="TS", help="Roll back merge by archive timestamp")
    parser.add_argument(
        "--prune-orphan-outputs",
        action="store_true",
        help="Move orphan outputs/chat/<sid> dirs into workspaces_archive (only moves with --apply)",
    )
    args = parser.parse_args(argv)
    home = Path(args.home)

    try:
        if args.rollback:
            result = run_rollback(home, args.rollback)
        elif args.apply:
            result = run_apply(home, prune_orphan_outputs=args.prune_orphan_outputs)
        else:
            result = run_dry_run(home, prune_orphan_outputs=args.prune_orphan_outputs)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except MigrationConflictError as exc:
        print(json.dumps({"error": str(exc), "code": "active_writer_conflict"}, ensure_ascii=False), file=sys.stderr)
        return 2
    except (MigrationVerificationError, NewerStoreSchemaError, OSError, ValueError, sqlite3.Error) as exc:
        print(json.dumps({"error": str(exc), "code": "migration_failed"}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
