"""Schema in the workspace chat database. DDL preserves the caller's transaction."""

from collections.abc import Iterable
import hashlib
import os
import sqlite3
import threading
import time
from typing import Any
import unicodedata

from deeptutor.services.practice.taxonomy import STEM_SUBJECT_IDS

_STEM_SUBJECT_IDS: tuple[str, ...] = STEM_SUBJECT_IDS

_SCHEMA = """
CREATE TABLE IF NOT EXISTS cognitive_kcs (
    kc_id              TEXT PRIMARY KEY,
    workspace_id       TEXT NOT NULL DEFAULT 'default',
    user_id            TEXT NOT NULL DEFAULT 'local',
    canonical_slug     TEXT NOT NULL,
    display_name       TEXT NOT NULL,
    domain_tag         TEXT NOT NULL DEFAULT '',
    knowledge_type     TEXT NOT NULL DEFAULT 'concept' CHECK (knowledge_type IN ('memory','concept','procedure','design')),
    status             TEXT NOT NULL DEFAULT 'active'  CHECK (status IN ('active','merged','archived')),
    merged_into_kc_id  TEXT REFERENCES cognitive_kcs(kc_id),
    origin_kind        TEXT NOT NULL DEFAULT 'practice' CHECK (origin_kind IN ('mastery_path','practice','reading','bootstrap','sample','manual')),
    refinement_tier    TEXT NOT NULL DEFAULT 'rule'     CHECK (refinement_tier IN ('user','mastery','structured','llm','rule','coarse')),
    initial_prior      REAL NOT NULL DEFAULT 0.25 CHECK (initial_prior BETWEEN 0.05 AND 0.85),
    created_at         REAL NOT NULL, updated_at REAL NOT NULL, deleted_at REAL
);
CREATE TABLE IF NOT EXISTS kc_aliases (
    user_id TEXT NOT NULL DEFAULT 'local',
    alias_norm TEXT NOT NULL, workspace_id TEXT NOT NULL DEFAULT 'default', domain_tag TEXT NOT NULL DEFAULT '',
    kc_id TEXT NOT NULL REFERENCES cognitive_kcs(kc_id),
    alias_kind TEXT NOT NULL DEFAULT 'label' CHECK (alias_kind IN ('user_correction','label','legacy_kc_id','legacy_kp_id','temporal_key','synonym')),
    confidence REAL NOT NULL DEFAULT 1.0, created_at REAL NOT NULL, updated_at REAL NOT NULL,
    PRIMARY KEY (user_id, workspace_id, domain_tag, alias_norm, alias_kind)
);
CREATE TABLE IF NOT EXISTS kc_objective_links (
    user_id TEXT NOT NULL DEFAULT 'local',
    workspace_id TEXT NOT NULL DEFAULT 'default', path_id TEXT NOT NULL, objective_id TEXT NOT NULL,
    kc_id TEXT NOT NULL REFERENCES cognitive_kcs(kc_id),
    weight REAL NOT NULL DEFAULT 1.0, is_primary INTEGER NOT NULL DEFAULT 1,
    required_visual_tasks_json TEXT NOT NULL DEFAULT '[]',
    linked_by TEXT NOT NULL DEFAULT 'exact' CHECK (linked_by IN ('exact','minted','migration','manual','verified_semantic')),
    created_at REAL NOT NULL, updated_at REAL NOT NULL,
    PRIMARY KEY (user_id, workspace_id, path_id, objective_id, kc_id)
);
CREATE TABLE IF NOT EXISTS kc_graph_edges (
    user_id TEXT NOT NULL DEFAULT 'local',
    edge_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'default',
    src_kc_id TEXT NOT NULL REFERENCES cognitive_kcs(kc_id), dst_kc_id TEXT NOT NULL REFERENCES cognitive_kcs(kc_id),
    edge_type TEXT NOT NULL CHECK (edge_type IN ('prerequisite_of','contrast_confused_with','part_of','related_to')),
    weight REAL NOT NULL DEFAULT 0.5, source_path_id TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL, deleted_at REAL,
    UNIQUE (user_id, workspace_id, src_kc_id, dst_kc_id, edge_type, source_path_id)
);
CREATE TABLE IF NOT EXISTS cognitive_evidence_log (
    event_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'default', user_id TEXT NOT NULL DEFAULT 'local',
    kc_id TEXT NOT NULL REFERENCES cognitive_kcs(kc_id),
    source_brain TEXT NOT NULL CHECK (source_brain IN ('mastery_path','practice','reading','chat','transfer','closed_book','fire_implicit','override')),
    source_ref_id TEXT NOT NULL DEFAULT '', path_id TEXT NOT NULL DEFAULT '', objective_id TEXT NOT NULL DEFAULT '',
    entry_id INTEGER, material_id TEXT NOT NULL DEFAULT '',
    event_kind TEXT NOT NULL CHECK (event_kind IN ('quiz_attempt','fsrs_review','qualitative_rubric','visual_check','transfer_challenge','closed_book_retest','micro_check','step_diagnosis','confirmation_check','fire_credit','learner_override','undo_reversal')),
    is_correct INTEGER CHECK (is_correct IS NULL OR is_correct IN (0,1)),
    score REAL, fsrs_rating INTEGER CHECK (fsrs_rating IS NULL OR fsrs_rating BETWEEN 1 AND 4),
    grading_tier TEXT NOT NULL DEFAULT 'deterministic' CHECK (grading_tier IN ('deterministic','sympy','rubric_verified','llm_unconfirmed','self_report')),
    hint_level INTEGER NOT NULL DEFAULT 0, answer_revealed INTEGER NOT NULL DEFAULT 0,
    is_generative INTEGER NOT NULL DEFAULT 1, is_closed_book INTEGER NOT NULL DEFAULT 0, is_transfer INTEGER NOT NULL DEFAULT 0,
    response_ms INTEGER, fluency_state TEXT NOT NULL DEFAULT '', confidence TEXT NOT NULL DEFAULT '',
    visual_task_verified TEXT NOT NULL DEFAULT '', misconception_code TEXT NOT NULL DEFAULT '',
    evidence_weight REAL NOT NULL DEFAULT 1.0, observed_at REAL NOT NULL, recorded_at REAL NOT NULL,
    sync_seq INTEGER NOT NULL DEFAULT 0, voided_at REAL, voided_by_event_id TEXT, payload_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS learner_kc_state (
    workspace_id TEXT NOT NULL DEFAULT 'default', user_id TEXT NOT NULL DEFAULT 'local',
    kc_id TEXT NOT NULL REFERENCES cognitive_kcs(kc_id), primary_material_id TEXT NOT NULL DEFAULT '',
    bkt_p_known REAL NOT NULL DEFAULT 0.25, bkt_p_peak REAL NOT NULL DEFAULT 0.25,
    bkt_p_init REAL NOT NULL DEFAULT 0.25, bkt_p_learn REAL NOT NULL DEFAULT 0.28,
    bkt_p_slip REAL NOT NULL DEFAULT 0.10, bkt_p_guess_mcq REAL NOT NULL DEFAULT 0.20, bkt_p_guess_gen REAL NOT NULL DEFAULT 0.05,
    bkt_personalized INTEGER NOT NULL DEFAULT 0,
    fsrs_stability_days REAL NOT NULL DEFAULT 0.0,
    fsrs_difficulty_d10 REAL NOT NULL DEFAULT 5.0 CHECK (fsrs_difficulty_d10 BETWEEN 1.0 AND 10.0),
    fsrs_card_state TEXT NOT NULL DEFAULT 'new' CHECK (fsrs_card_state IN ('new','learning','review','relearning')),
    fsrs_reps INTEGER NOT NULL DEFAULT 0, fsrs_lapses INTEGER NOT NULL DEFAULT 0, fsrs_consecutive_lapses INTEGER NOT NULL DEFAULT 0,
    lapse_review_status TEXT NOT NULL DEFAULT '', first_lapse_event_id TEXT NOT NULL DEFAULT '', first_lapse_at REAL,
    fsrs_due_at REAL, acquisition_score REAL NOT NULL DEFAULT 0.0,
    verified_attempts INTEGER NOT NULL DEFAULT 0, total_attempts INTEGER NOT NULL DEFAULT 0,
    card_count INTEGER NOT NULL DEFAULT 0, due_count INTEGER NOT NULL DEFAULT 0,
    qualitative_status TEXT NOT NULL DEFAULT 'none' CHECK (qualitative_status IN ('none','provisional','confirmed','revoked')),
    visual_achievements_json TEXT NOT NULL DEFAULT '[]',
    closed_book_pending INTEGER NOT NULL DEFAULT 0, closed_book_passed_at REAL,
    pending_confirmation INTEGER NOT NULL DEFAULT 0, transfer_verified INTEGER NOT NULL DEFAULT 0,
    override_state TEXT NOT NULL DEFAULT '' CHECK (override_state IN ('','mastered_manual','deferred','pinned_weak')),
    override_note TEXT NOT NULL DEFAULT '',
    epistemic_tier TEXT NOT NULL DEFAULT 'unseen' CHECK (epistemic_tier IN ('unseen','learning','provisional_mastered','mastered_fresh','mastered_decaying','misconception_active','self_claimed')),
    last_evidence_at REAL, last_verified_at REAL, last_event_id TEXT NOT NULL DEFAULT '', updated_at REAL NOT NULL,
    PRIMARY KEY (workspace_id, user_id, kc_id)
);
CREATE TABLE IF NOT EXISTS cognitive_bitemporal_edges (
    concept_key TEXT NOT NULL DEFAULT '',
    edge_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'default', user_id TEXT NOT NULL DEFAULT 'local',
    kc_id TEXT NOT NULL REFERENCES cognitive_kcs(kc_id),
    surface TEXT NOT NULL CHECK (surface IN ('mastery','practice','reading','chat','quiz','notebook','book','partner','cowriter')),
    epistemic_state TEXT NOT NULL CHECK (epistemic_state IN ('misconception','fragile','provisional','mastered','decaying')),
    summary TEXT NOT NULL, source_event_id TEXT REFERENCES cognitive_evidence_log(event_id),
    evidence_ref TEXT NOT NULL DEFAULT '', valid_from REAL NOT NULL, invalid_at REAL, recorded_at REAL NOT NULL,
    supersedes_edge_id TEXT REFERENCES cognitive_bitemporal_edges(edge_id),
    superseded_by_edge_id TEXT REFERENCES cognitive_bitemporal_edges(edge_id)
);
CREATE TABLE IF NOT EXISTS memory_claims_index (
    claim_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT '*', user_id TEXT NOT NULL DEFAULT 'local',
    layer TEXT NOT NULL CHECK (layer IN ('L2','L3','journal','profile')), doc_key TEXT NOT NULL, entry_id TEXT NOT NULL,
    claim_kind TEXT NOT NULL CHECK (claim_kind IN ('style_preference','learning_goal','domain_scope','behavioral_pattern','mastery_claim','misconception_claim','session_handoff')),
    authority_tier INTEGER NOT NULL CHECK (authority_tier BETWEEN 1 AND 5),
    kc_ids_json TEXT NOT NULL DEFAULT '[]',
    claimed_polarity TEXT NOT NULL DEFAULT 'neutral' CHECK (claimed_polarity IN ('positive_mastery','negative_weakness','neutral')),
    raw_text_hash TEXT NOT NULL,
    arbitration_status TEXT NOT NULL DEFAULT 'valid' CHECK (arbitration_status IN ('valid','superseded_by_decay','superseded_by_breakthrough','quarantined_overclaim','quarantined_injection','stale_scope')),
    arbitration_note TEXT NOT NULL DEFAULT '', evaluated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS cognitive_projection_outbox (
    user_id TEXT NOT NULL DEFAULT 'local',
    outbox_id INTEGER PRIMARY KEY AUTOINCREMENT, workspace_id TEXT NOT NULL DEFAULT 'default',
    target_store TEXT NOT NULL CHECK (target_store IN ('mastery_sqlite','memory_audit')), target_id TEXT NOT NULL,
    event_id TEXT NOT NULL REFERENCES cognitive_evidence_log(event_id), payload_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','applied','dead_letter')),
    attempts INTEGER NOT NULL DEFAULT 0, last_error TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL, applied_at REAL
);
CREATE VIEW IF NOT EXISTS learner_knowledge_state AS
SELECT s.kc_id, s.kc_id AS knowledge_point_id, s.workspace_id, s.user_id, k.display_name AS label, s.primary_material_id AS material_id,
       s.bkt_p_known AS p_mastery, s.bkt_p_peak AS p_peak, s.verified_attempts, s.total_attempts AS attempts,
       s.card_count, s.due_count, s.fsrs_stability_days AS stability_days, s.fsrs_difficulty_d10 AS difficulty_d10, s.acquisition_score,
       s.epistemic_tier AS status, s.closed_book_pending AS closed_book_blocked, s.last_verified_at, s.updated_at
FROM learner_kc_state s JOIN cognitive_kcs k ON k.kc_id = s.kc_id
WHERE k.status = 'active' AND k.deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS cognition_snapshot_scope ON learner_kc_state(user_id,workspace_id,last_evidence_at);
CREATE INDEX IF NOT EXISTS cognition_event_scope ON cognitive_evidence_log(user_id,workspace_id,kc_id,observed_at,event_id);
CREATE INDEX IF NOT EXISTS idx_cognitive_kcs_slug ON cognitive_kcs(user_id,workspace_id,canonical_slug);
CREATE INDEX IF NOT EXISTS idx_cel_misconception_scope ON cognitive_evidence_log(misconception_code, voided_at, observed_at);
CREATE UNIQUE INDEX IF NOT EXISTS cognition_local_sequence ON cognitive_evidence_log(sync_seq);
CREATE UNIQUE INDEX IF NOT EXISTS cognition_projection_once ON cognitive_projection_outbox(event_id,target_store,target_id);
CREATE INDEX IF NOT EXISTS idx_cognitive_kcs_domain ON cognitive_kcs(user_id, workspace_id, domain_tag, status);
CREATE INDEX IF NOT EXISTS idx_cognitive_kcs_origin ON cognitive_kcs(origin_kind, workspace_id);
CREATE INDEX IF NOT EXISTS idx_kc_edges_src ON kc_graph_edges(src_kc_id, edge_type);
CREATE INDEX IF NOT EXISTS idx_kc_edges_dst ON kc_graph_edges(dst_kc_id, edge_type);
CREATE INDEX IF NOT EXISTS idx_kc_aliases_kc ON kc_aliases(kc_id);
CREATE INDEX IF NOT EXISTS idx_kc_obj_path ON kc_objective_links(path_id, objective_id);
CREATE INDEX IF NOT EXISTS idx_kc_obj_kc ON kc_objective_links(kc_id);
CREATE INDEX IF NOT EXISTS idx_cbt_scope_kc ON cognitive_bitemporal_edges(user_id, workspace_id, kc_id);
CREATE INDEX IF NOT EXISTS idx_cbt_source_event ON cognitive_bitemporal_edges(user_id, workspace_id, source_event_id);
"""

_COGNITION_EXTRA_INDEXES: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_cognitive_kcs_slug ON cognitive_kcs(user_id,workspace_id,canonical_slug)",
    "CREATE INDEX IF NOT EXISTS idx_cel_misconception_scope ON cognitive_evidence_log(misconception_code, voided_at, observed_at)",
    "CREATE INDEX IF NOT EXISTS idx_cognitive_kcs_domain ON cognitive_kcs(user_id, workspace_id, domain_tag, status)",
    "CREATE INDEX IF NOT EXISTS idx_cognitive_kcs_origin ON cognitive_kcs(origin_kind, workspace_id)",
    "CREATE INDEX IF NOT EXISTS idx_kc_edges_src ON kc_graph_edges(src_kc_id, edge_type)",
    "CREATE INDEX IF NOT EXISTS idx_kc_edges_dst ON kc_graph_edges(dst_kc_id, edge_type)",
    "CREATE INDEX IF NOT EXISTS idx_kc_aliases_kc ON kc_aliases(kc_id)",
    "CREATE INDEX IF NOT EXISTS idx_kc_obj_path ON kc_objective_links(path_id, objective_id)",
    "CREATE INDEX IF NOT EXISTS idx_kc_obj_kc ON kc_objective_links(kc_id)",
    "CREATE INDEX IF NOT EXISTS idx_cbt_scope_kc ON cognitive_bitemporal_edges(user_id, workspace_id, kc_id)",
    "CREATE INDEX IF NOT EXISTS idx_cbt_source_event ON cognitive_bitemporal_edges(user_id, workspace_id, source_event_id)",
)

_COGNITION_SCHEMA_LOCK = threading.Lock()
_COGNITION_SCHEMA_READY: set[tuple[str, int, int]] = set()


def reset_cognition_schema_cache() -> None:
    with _COGNITION_SCHEMA_LOCK:
        _COGNITION_SCHEMA_READY.clear()


def _cognition_db_cache_key(conn: sqlite3.Connection) -> tuple[str, int, int] | None:
    try:
        rows = conn.execute("PRAGMA database_list").fetchall()
    except sqlite3.Error:
        return None
    db_file = ""
    for row in rows:
        if len(row) >= 3 and str(row[1]) == "main":
            db_file = str(row[2] or "").strip()
            break
    if not db_file or db_file == ":memory:":
        return None
    try:
        st = os.stat(db_file)
    except OSError:
        return None
    if int(st.st_size) <= 0:
        return None
    return (os.path.abspath(db_file), int(st.st_dev), int(st.st_ino))


def ensure_review_material_sources(conn: sqlite3.Connection) -> None:
    """Recover the book assignment of pre-upgrade reviews on their owning device."""
    if conn.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='index' AND name='cognition_review_source_v2'"
    ).fetchone():
        return
    columns = {row[1] for row in conn.execute("PRAGMA table_info(notebook_entries)")}
    if not {"id", "origin_type", "origin_ref", "material_id"} <= columns:
        return
    from deeptutor.multi_user.learning_access import notebook_entry_material_sql

    source = notebook_entry_material_sql("n")
    conn.execute("SAVEPOINT recover_review_materials")
    try:
        conn.execute(
            "CREATE INDEX IF NOT EXISTS cognition_review_source_v2 ON cognitive_evidence_log(entry_id)"
        )
        repaired = conn.execute(
            f"""UPDATE cognitive_evidence_log AS e SET material_id=({source})
                FROM notebook_entries n
                WHERE e.entry_id=n.id AND e.source_brain IN ('practice','fire_implicit','closed_book','transfer')
                AND e.material_id='' AND ({source})!='' AND e.path_id!=({source})
                RETURNING user_id,workspace_id,kc_id"""  # nosec B608 - fixed source expression
        ).fetchall()
        if repaired:
            conn.execute(
                """UPDATE cognitive_evidence_log AS reversal SET material_id=original.material_id
                FROM cognitive_evidence_log original WHERE original.voided_by_event_id=reversal.event_id
                AND original.user_id=reversal.user_id AND original.workspace_id=reversal.workspace_id
                AND reversal.event_kind='undo_reversal' AND reversal.material_id='' AND original.material_id!=''"""
            )
            from .identity import follow_kc
            from .store import rebuild_kc_projections

            for user, workspace, kc in {tuple(row) for row in repaired}:
                if canonical := follow_kc(conn, user, workspace, kc):
                    rebuild_kc_projections(
                        conn, user_id=user, workspace_id=workspace, kc_id=canonical
                    )
    except BaseException:
        conn.execute("ROLLBACK TO recover_review_materials")
        raise
    finally:
        conn.execute("RELEASE recover_review_materials")


def ensure_cognition_schema(conn: sqlite3.Connection) -> None:
    cache_key = _cognition_db_cache_key(conn)
    if cache_key is not None:
        with _COGNITION_SCHEMA_LOCK:
            if cache_key in _COGNITION_SCHEMA_READY:
                return

    installed = conn.execute(
        """SELECT sql FROM sqlite_master WHERE type='table' AND name='learner_kc_state'
        AND EXISTS (SELECT 1 FROM sqlite_master WHERE type='view' AND name='learner_knowledge_state')"""
    ).fetchone()
    if installed:
        for name, definition in (
            ("lapse_review_status", "TEXT NOT NULL DEFAULT ''"),
            ("first_lapse_event_id", "TEXT NOT NULL DEFAULT ''"),
            ("first_lapse_at", "REAL"),
        ):
            if name in installed[0]:
                continue
            try:
                conn.execute(f"ALTER TABLE learner_kc_state ADD COLUMN {name} {definition}")
            except sqlite3.OperationalError:
                # Concurrent upgrades can both observe the old schema.
                if not any(
                    row[1] == name for row in conn.execute("PRAGMA table_info(learner_kc_state)")
                ):
                    raise
        for idx_sql in _COGNITION_EXTRA_INDEXES:
            conn.execute(idx_sql)
        ensure_review_material_sources(conn)
        post_key = cache_key or _cognition_db_cache_key(conn)
        if post_key is not None:
            with _COGNITION_SCHEMA_LOCK:
                _COGNITION_SCHEMA_READY.add(post_key)
        return
    # Older closed-book builds materialized this name as a table. Retain its
    # original values until the account-scoped backfill has consumed them.
    conn.execute("SAVEPOINT install_cognition")
    try:
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='learner_knowledge_state'"
        ).fetchone():
            conn.execute(
                "ALTER TABLE learner_knowledge_state RENAME TO learner_knowledge_state_legacy_v1"
            )
        alias_columns = {column[1] for column in conn.execute("PRAGMA table_info(kc_aliases)")}
        if "canonical_kc_id" in alias_columns:
            conn.execute("ALTER TABLE kc_aliases RENAME TO kc_aliases_legacy_v1")
        for statement in _SCHEMA.split(";"):
            if statement.strip():
                conn.execute(statement)
        ensure_review_material_sources(conn)
    except BaseException:
        conn.execute("ROLLBACK TO install_cognition")
        raise
    finally:
        conn.execute("RELEASE install_cognition")
    post_key = _cognition_db_cache_key(conn)
    if post_key is not None and not conn.in_transaction:
        with _COGNITION_SCHEMA_LOCK:
            _COGNITION_SCHEMA_READY.add(post_key)


def _iter_registry_kcs(registry: Any) -> list[Any]:
    if hasattr(registry, "iter_kcs"):
        return list(registry.iter_kcs())
    if hasattr(registry, "kcs") and isinstance(registry.kcs, dict):
        return list(registry.kcs.values())
    if hasattr(registry, "subjects") and isinstance(registry.subjects, dict):
        subject_ids = list(registry.subjects)
    else:
        subject_ids = list(_STEM_SUBJECT_IDS)
    collected: list[Any] = []
    seen: set[str] = set()
    for sid in subject_ids:
        try:
            items = registry.iter_subject_kcs(sid)
        except (KeyError, ValueError, LookupError):
            continue
        for kc in items:
            kid = str(getattr(kc, "atlas_kc_id", "") or "")
            if kid and kid not in seen:
                seen.add(kid)
                collected.append(kc)
    return collected


def _norm_kc_label(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(text)).casefold().split())


def _lookup_registry_kcs_by_ids(registry: Any, wanted: set[str]) -> list[Any]:
    matched: list[Any] = []
    seen: set[str] = set()
    if hasattr(registry, "get_kc"):
        for kid in wanted:
            try:
                kc = registry.get_kc(kid)
            except (KeyError, ValueError, LookupError):
                kc = None
            if kc is not None:
                slug = str(getattr(kc, "atlas_kc_id", "") or "").strip().casefold()
                if slug and slug not in seen:
                    seen.add(slug)
                    matched.append(kc)
    elif hasattr(registry, "kcs") and isinstance(registry.kcs, dict):
        for kid in wanted:
            kc = registry.kcs.get(kid)
            if kc is not None:
                slug = str(getattr(kc, "atlas_kc_id", "") or "").strip().casefold()
                if slug and slug not in seen:
                    seen.add(slug)
                    matched.append(kc)
    if len(seen) < len(wanted):
        for kc in _iter_registry_kcs(registry):
            slug = str(getattr(kc, "atlas_kc_id", "") or "").strip().casefold()
            if not slug or slug in seen:
                continue
            if slug in wanted:
                seen.add(slug)
                matched.append(kc)
    return matched


def project_stem_atlas_to_cognition(
    conn: sqlite3.Connection,
    *,
    user_id: str | None = None,
    workspace_id: str | None = None,
    registry: Any | None = None,
    now: float | None = None,
    kc_ids: Iterable[str] | None = None,
) -> tuple[int, int]:
    """Idempotent projection of STEM Mastery Atlas KCs and prerequisite edges.

    Full Atlas projection (KCs, prerequisite edges, legacy & label aliases) runs
    only on ``workspace_id == 'default'`` when ``kc_ids is None``. Non-default
    workspaces never bulk-clone the ~13,560-row seed graph; when ``kc_ids`` is
    supplied, only minimal ``origin_kind='bootstrap'`` FK stub rows for the
    requested KCs are inserted.
    """
    from .identity import scope_keys

    ensure_cognition_schema(conn)
    user, workspace = scope_keys(user_id, workspace_id)
    ts = float(now) if now is not None else time.time()
    valid_types = {"memory", "concept", "procedure", "design"}

    if kc_ids is None and workspace != "default":
        return 0, 0

    if registry is None:
        try:
            from deeptutor.learning.atlas.loader import get_atlas_registry

            registry = get_atlas_registry()
        except (ImportError, FileNotFoundError, OSError, ValueError):
            return 0, 0

    if kc_ids is not None:
        wanted = {str(k).strip().casefold() for k in kc_ids if str(k or "").strip()}
        if not wanted:
            return 0, 0
        stub_kcs = _lookup_registry_kcs_by_ids(registry, wanted)
        if not stub_kcs:
            return 0, 0
        stub_rows: list[tuple[Any, ...]] = []
        for kc in stub_kcs:
            slug = str(getattr(kc, "atlas_kc_id", "") or "").strip()
            if not slug:
                continue
            kc_id = slug.casefold()
            subj_id = str(getattr(kc, "subject_id", "") or "").strip()
            name_zh = str(getattr(kc, "name_zh", "") or slug).strip()
            kp_type = str(getattr(kc, "kp_type", "concept") or "concept").strip().lower()
            if kp_type not in valid_types:
                kp_type = "concept"
            stub_rows.append(
                (
                    kc_id,
                    workspace,
                    user,
                    slug,
                    name_zh,
                    f"stem_atlas:{subj_id}" if subj_id else "stem_atlas",
                    kp_type,
                    "active",
                    "bootstrap",
                    "structured",
                    0.25,
                    ts,
                    ts,
                )
            )
        if not stub_rows:
            return 0, 0
        before_changes = conn.total_changes
        conn.executemany(
            """INSERT OR IGNORE INTO cognitive_kcs(
                kc_id, workspace_id, user_id, canonical_slug, display_name, domain_tag,
                knowledge_type, status, origin_kind, refinement_tier, initial_prior,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            stub_rows,
        )
        return max(0, conn.total_changes - before_changes), 0

    kcs = _iter_registry_kcs(registry)
    if not kcs:
        return 0, 0

    # Step A: upsert bootstrap KCs (default workspace full projection)
    known_kc_ids: set[str] = set()
    kc_rows: list[tuple[Any, ...]] = []
    for kc in kcs:
        slug = str(getattr(kc, "atlas_kc_id", "") or "").strip()
        if not slug:
            continue
        kc_id = slug.casefold()
        known_kc_ids.add(kc_id)
        subj_id = str(getattr(kc, "subject_id", "") or "").strip()
        name_zh = str(getattr(kc, "name_zh", "") or slug).strip()
        kp_type = str(getattr(kc, "kp_type", "concept") or "concept").strip().lower()
        if kp_type not in valid_types:
            kp_type = "concept"
        kc_rows.append(
            (
                kc_id,
                workspace,
                user,
                slug,
                name_zh,
                f"stem_atlas:{subj_id}" if subj_id else "stem_atlas",
                kp_type,
                "active",
                "bootstrap",
                "structured",
                0.25,
                ts,
                ts,
            )
        )

    conn.executemany(
        """INSERT OR IGNORE INTO cognitive_kcs(
            kc_id, workspace_id, user_id, canonical_slug, display_name, domain_tag,
            knowledge_type, status, origin_kind, refinement_tier, initial_prior,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        kc_rows,
    )

    # Step B: upsert prerequisite_of edges (respecting cognitive_kcs foreign keys)
    raw_edges: list[tuple[str, str, float]] = []
    if hasattr(registry, "iter_edges"):
        for edge in registry.iter_edges():
            if isinstance(edge, dict):
                src = str(edge.get("src_kc_id") or edge.get("src") or edge.get("from") or "")
                dst = str(edge.get("dst_kc_id") or edge.get("dst") or edge.get("to") or "")
                wt = float(edge.get("weight", 1.0) or 1.0)
            elif isinstance(edge, (tuple, list)) and len(edge) >= 2:
                src = str(edge[0] or "")
                dst = str(edge[1] or "")
                wt = float(edge[2]) if len(edge) >= 3 and edge[2] is not None else 1.0
            else:
                src = str(getattr(edge, "src_kc_id", "") or "")
                dst = str(getattr(edge, "dst_kc_id", "") or "")
                wt = float(getattr(edge, "weight", 1.0) or 1.0)
            if src and dst:
                raw_edges.append((src, dst, wt))

    if not raw_edges:
        for kc in kcs:
            dst = str(getattr(kc, "atlas_kc_id", "") or "").strip()
            for src in getattr(kc, "prerequisite_ids", ()) or ():
                if src and dst:
                    raw_edges.append((str(src).strip(), dst, 1.0))

    edge_rows: list[tuple[Any, ...]] = []
    seen_edges: set[tuple[str, str]] = set()
    for src_raw, dst_raw, wt in raw_edges:
        src_id = src_raw.strip().casefold()
        dst_id = dst_raw.strip().casefold()
        if (
            not src_id
            or not dst_id
            or src_id == dst_id
            or src_id not in known_kc_ids
            or dst_id not in known_kc_ids
            or (src_id, dst_id) in seen_edges
        ):
            continue
        seen_edges.add((src_id, dst_id))
        edge_id = "edge_" + hashlib.sha256(
            f"{user}:{workspace}:{src_id}->{dst_id}:prerequisite_of".encode("utf-8")
        ).hexdigest()[:24]
        edge_rows.append(
            (
                user,
                edge_id,
                workspace,
                src_id,
                dst_id,
                "prerequisite_of",
                max(0.0, min(1.0, float(wt))),
                "stem_atlas_v2",
                ts,
            )
        )

    if edge_rows:
        conn.executemany(
            """INSERT OR IGNORE INTO kc_graph_edges(
                user_id, edge_id, workspace_id, src_kc_id, dst_kc_id,
                edge_type, weight, source_path_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            edge_rows,
        )

    alias_rows: list[tuple[Any, ...]] = []
    seen_aliases: set[tuple[str, str, str]] = set()
    for kc in kcs:
        slug = str(getattr(kc, "atlas_kc_id", "") or "").strip()
        if not slug:
            continue
        kc_id = slug.casefold()
        subj_id = str(getattr(kc, "subject_id", "") or "").strip()
        domain_tag = f"stem_atlas:{subj_id}" if subj_id else "stem_atlas"
        name_zh = str(getattr(kc, "name_zh", "") or slug).strip()
        label_norm = _norm_kc_label(name_zh)
        if label_norm and (domain_tag, label_norm, "label") not in seen_aliases:
            seen_aliases.add((domain_tag, label_norm, "label"))
            alias_rows.append(
                (user, label_norm, workspace, domain_tag, kc_id, "label", 1.0, ts, ts)
            )
        for legacy_id in getattr(kc, "legacy_v1_kc_ids", ()) or ():
            clean_legacy = str(legacy_id or "").strip().casefold()
            if (
                not clean_legacy
                or clean_legacy in known_kc_ids
                or (domain_tag, clean_legacy, "legacy_kc_id") in seen_aliases
            ):
                continue
            seen_aliases.add((domain_tag, clean_legacy, "legacy_kc_id"))
            alias_rows.append(
                (user, clean_legacy, workspace, domain_tag, kc_id, "legacy_kc_id", 1.0, ts, ts)
            )
    if alias_rows:
        conn.executemany(
            """INSERT OR IGNORE INTO kc_aliases(
                user_id, alias_norm, workspace_id, domain_tag, kc_id,
                alias_kind, confidence, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            alias_rows,
        )

    return len(kc_rows), len(edge_rows)
