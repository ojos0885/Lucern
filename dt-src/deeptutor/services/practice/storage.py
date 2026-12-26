"""Transactional review history and import staging in the user's notebook DB."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import inspect
import json
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Mapping
import uuid

from deeptutor.learning.scheduler import ACTIVE_SCHEDULER_VERSION
from deeptutor.multi_user.learning_access import assigned_reading_material_ids
from deeptutor.services.storage.sqlite_conn import connect_sqlite

logger = logging.getLogger(__name__)

from . import drafts as _drafts
from .scheduler import (
    CONFIDENCE_PROB,
    DAY,
    ConfidenceLevel,
    Rating,
    apply_fsrs_fuzz_load_balance,
    compute_card_retrievability,
    compute_target_pace_ms,
    day_bounds,
    has_review_history,
    load_study_target,
    schedule,
    validate_review_time,
)

# Legacy correct or manually mastered questions start with a three-day interval.
# Once reviewed, the saved adaptive schedule is authoritative.
_DUE_AT_SQL = """(CASE WHEN (n.resolved=1 OR n.is_correct=1)
    AND COALESCE(r.review_count, 0)=0 THEN n.updated_at + 259200
    ELSE COALESCE(r.due_at, n.created_at) END)"""

# Round 69 P0.1 (Q3): Unattempted external question-bank imports (`target="bank"`) live in the
# paced New Pool (`new_cards_per_day`) rather than masquerading as urgent Day-1 due reviews.
_IS_UNSEEN_BANK_SQL = """(r.entry_id IS NULL
    AND COALESCE(n.resolved, 0) = 0
    AND COALESCE(n.is_correct, 0) = 0
    AND COALESCE(n.result, 'ungraded') = 'ungraded'
    AND (n.origin_type = 'external_import' OR n.source = 'import'))"""


def ensure_review_sequence(conn: sqlite3.Connection) -> None:
    """Install one transactional clock for all writers, including bulk SQL imports.

    Keep the counter after deletes. On first use move the *entire* legacy
    stream above its old high water, including ties and nonzero undo rows.
    Reserve a new JS-safe range even if the old highest row was deleted.
    """
    def ready() -> bool:
        return conn.execute(
            """SELECT count(*) FROM sqlite_master WHERE
               (type='table' AND name='practice_review_clock') OR
               (type='trigger' AND tbl_name='practice_review_events' AND
                name IN ('practice_review_seq_insert', 'practice_review_seq_change'))"""
        ).fetchone()[0] == 3

    if ready():
        return
    own = not conn.in_transaction
    if own:
        conn.execute("BEGIN IMMEDIATE")
    try:
        if not ready():
            columns = {row[1] for row in conn.execute("PRAGMA table_info(practice_review_events)")}
            if "sync_seq" not in columns:
                conn.execute("ALTER TABLE practice_review_events ADD COLUMN sync_seq INTEGER NOT NULL DEFAULT 0")
            if "undone_at" not in columns:
                conn.execute("ALTER TABLE practice_review_events ADD COLUMN undone_at REAL")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS practice_review_clock(
                    id INTEGER PRIMARY KEY CHECK(id=1),
                    high_water INTEGER NOT NULL CHECK(high_water BETWEEN 0 AND 9007199254740991))"""
            )
            conn.execute("INSERT OR IGNORE INTO practice_review_clock VALUES(1, ?)", (1 << 40,))
            conn.execute(
                """UPDATE practice_review_clock SET high_water=MAX(high_water,
                    COALESCE((SELECT MAX(rowid) FROM practice_review_events),0),
                    COALESCE((SELECT MAX(sync_seq) FROM practice_review_events),0))"""
            )
            conn.execute(
                """WITH numbered AS MATERIALIZED (
                    SELECT rowid AS rid, row_number() OVER (
                        ORDER BY MAX(rowid,COALESCE(sync_seq,0)),rowid
                    ) AS pos FROM practice_review_events
                )
                UPDATE practice_review_events AS e SET sync_seq=
                    (SELECT high_water FROM practice_review_clock) + numbered.pos
                FROM numbered WHERE e.rowid=numbered.rid"""
            )
            conn.execute(
                """UPDATE practice_review_clock SET high_water=high_water+
                   (SELECT count(*) FROM practice_review_events)"""
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_review_sync_seq ON practice_review_events(sync_seq)"
            )
            # AFTER INSERT replaces even an imported foreign sequence. Both
            # changes roll back with the outer statement. Never use executescript
            # here: it would commit the caller's in-progress sync bundle.
            tick = """
                BEGIN
                    SELECT CASE WHEN NOT EXISTS(
                        SELECT 1 FROM practice_review_clock WHERE id=1 AND high_water<9007199254740991
                    ) THEN RAISE(ABORT,'Review sequence unavailable') END;
                    UPDATE practice_review_clock SET high_water=high_water+1 WHERE id=1;
                    UPDATE practice_review_events SET sync_seq=(
                        SELECT high_water FROM practice_review_clock WHERE id=1
                    ) WHERE rowid=NEW.rowid;
                END"""
            conn.execute(
                """CREATE TRIGGER IF NOT EXISTS practice_review_seq_insert
                   AFTER INSERT ON practice_review_events""" + tick
            )
            conn.execute(
                """CREATE TRIGGER IF NOT EXISTS practice_review_seq_change
                   AFTER UPDATE OF undone_at,rating,answer,reviewed_at,outcome_json ON practice_review_events
                   WHEN NEW.undone_at IS NOT OLD.undone_at OR NEW.rating IS NOT OLD.rating
                     OR NEW.answer IS NOT OLD.answer OR NEW.reviewed_at IS NOT OLD.reviewed_at
                     OR NEW.outcome_json IS NOT OLD.outcome_json""" + tick
            )
        if own:
            conn.commit()
    except BaseException:
        if own:
            conn.rollback()
        raise


def _utc_second_iso(ts: float) -> str:
    """Format a Unix timestamp to exact second-precision UTC ISO-8601 (never collapsed by day)."""
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ensure_review_event_hint_columns(conn: sqlite3.Connection) -> None:
    """T6 answer record: how much help the learner used before answering.

    ``practice_review_events`` predates hints, so the three columns are added in
    place. SQLite has no ``ADD COLUMN IF NOT EXISTS``; the table itself is
    authoritative and the PRAGMA read is cheap on the single-user DB.
    """
    columns = {row[1] for row in conn.execute("PRAGMA table_info(practice_review_events)")}
    for name, ddl in (
        ("hint_level_used", "INTEGER NOT NULL DEFAULT 0"),
        ("hint_used_at", "REAL"),
        ("answer_revealed", "INTEGER NOT NULL DEFAULT 0"),
        # T15: undo needs the state this attempt replaced. A snapshot beats a
        # recomputed guess — the schedule has already consumed the event.
        ("prev_state_json", "TEXT"),
        ("resolved_before", "INTEGER"),
        ("undone_at", "REAL"),
        ("response_time_ms", "INTEGER"),
        ("response_time_before", "REAL"),
        ("mastery_undo_json", "TEXT"),
        ("growth_undo_json", "TEXT"),
        # M8-Review: Rich attempt archive binding, session-scoped recap, cram mode, misconception aggregation
        ("artifact_id", "TEXT NOT NULL DEFAULT ''"),
        ("session_run_id", "TEXT NOT NULL DEFAULT ''"),
        ("is_cram", "INTEGER NOT NULL DEFAULT 0"),
        ("misconception_code", "TEXT NOT NULL DEFAULT ''"),
        # v1.2.9 FSRS-7 zero-rework foundation: exact second-precision UTC timestamp & scheduler version
        ("reviewed_at_iso", "TEXT NOT NULL DEFAULT ''"),
        ("scheduler_version", "TEXT NOT NULL DEFAULT 'fsrs-6'"),
    ):
        if name not in columns:
            conn.execute(f"ALTER TABLE practice_review_events ADD COLUMN {name} {ddl}")
    ensure_review_sequence(conn)


def _ensure_grade_token_columns(conn: sqlite3.Connection) -> None:
    cols = {row[1] for row in conn.execute("PRAGMA table_info(practice_grade_tokens)").fetchall()}
    if not cols:
        return
    for name, ddl in (
        ("question_digest", "TEXT NOT NULL DEFAULT ''"),
        ("answer_digest", "TEXT NOT NULL DEFAULT ''"),
        ("confirmation_source_request_id", "TEXT NOT NULL DEFAULT ''"),
        ("artifact_id", "TEXT NOT NULL DEFAULT ''"),
        ("misconception_code", "TEXT NOT NULL DEFAULT ''"),
    ):
        if name not in cols:
            conn.execute(f"ALTER TABLE practice_grade_tokens ADD COLUMN {name} {ddl}")


def _compact_outcome_json_for_storage(outcome: dict[str, Any]) -> str:
    """Keep persisted `outcome_json` strictly < 1.5 KB (immune to sync truncation)."""
    raw = json.dumps(outcome, ensure_ascii=False)
    if len(raw.encode("utf-8")) < 1500:
        return raw
    slim = dict(outcome)
    if isinstance(slim.get("fire_credited_labels"), list) and len(slim["fire_credited_labels"]) > 3:
        slim["fire_credited_labels"] = list(slim["fire_credited_labels"][:3])
    slim.pop("ab_assignments", None)
    raw = json.dumps(slim, ensure_ascii=False)
    if len(raw.encode("utf-8")) < 1500:
        return raw
    slim.pop("reward_pulse", None)
    raw = json.dumps(slim, ensure_ascii=False)
    if len(raw.encode("utf-8")) < 1500:
        return raw
    slim.pop("fire_credited_labels", None)
    raw = json.dumps(slim, ensure_ascii=False)
    if len(raw.encode("utf-8")) < 1500:
        return raw
    slim.pop("mastery_sync", None)
    return json.dumps(slim, ensure_ascii=False)


def _ensure_review_state_columns(conn: sqlite3.Connection) -> None:
    """Additive schema upgrades on practice_review_state (R65 suspension + R72 FSRS DSR + M8-STEM FIRe)."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(practice_review_state)")}
    for name, ddl in (
        ("suspended", "INTEGER NOT NULL DEFAULT 0"),
        ("stability", "REAL"),
        ("difficulty", "REAL"),
        ("card_state", "TEXT NOT NULL DEFAULT 'review'"),
        ("effective_anchor_at", "REAL"),
        ("last_explicit_stability", "REAL"),
        ("consecutive_implicit_count", "INTEGER NOT NULL DEFAULT 0"),
        ("fsrs_checkpoint_json", "TEXT"),
    ):
        if name not in columns:
            try:
                conn.execute(f"ALTER TABLE practice_review_state ADD COLUMN {name} {ddl}")
            except sqlite3.OperationalError:
                migrated = {
                    row[1] for row in conn.execute("PRAGMA table_info(practice_review_state)")
                }
                if name not in migrated:
                    raise


def ensure_implicit_credit_schema(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS practice_implicit_credit_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_entry_id INTEGER NOT NULL REFERENCES notebook_entries(id) ON DELETE CASCADE,
            target_entry_id INTEGER NOT NULL REFERENCES notebook_entries(id) ON DELETE CASCADE,
            prereq_kp_id TEXT NOT NULL,
            gamma REAL NOT NULL DEFAULT 0.35,
            prev_due_at REAL NOT NULL,
            new_due_at REAL NOT NULL,
            credited_at REAL NOT NULL,
            source_request_id TEXT,
            target_version INTEGER,
            revoked_at REAL,
            hop_depth INTEGER NOT NULL DEFAULT 1,
            prev_effective_anchor_at REAL,
            new_effective_anchor_at REAL,
            prev_stability REAL,
            new_stability REAL,
            prev_implicit_count INTEGER NOT NULL DEFAULT 0,
            new_implicit_count INTEGER NOT NULL DEFAULT 0
        )
    """)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(practice_implicit_credit_events)")}
    for name, kind in (
        ("source_request_id", "TEXT"),
        ("target_version", "INTEGER"),
        ("revoked_at", "REAL"),
        ("hop_depth", "INTEGER NOT NULL DEFAULT 1"),
        ("prev_effective_anchor_at", "REAL"),
        ("new_effective_anchor_at", "REAL"),
        ("prev_stability", "REAL"),
        ("new_stability", "REAL"),
        ("prev_implicit_count", "INTEGER NOT NULL DEFAULT 0"),
        ("new_implicit_count", "INTEGER NOT NULL DEFAULT 0"),
    ):
        if name not in columns:
            try:
                conn.execute(f"ALTER TABLE practice_implicit_credit_events ADD COLUMN {name} {kind}")
            except sqlite3.OperationalError:
                # Another process may have opened and migrated the same store.
                migrated = {
                    row[1] for row in conn.execute("PRAGMA table_info(practice_implicit_credit_events)")
                }
                if name not in migrated:
                    raise
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_fire_credit_target_day
        ON practice_implicit_credit_events(target_entry_id, credited_at)
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_fire_credit_source_request
        ON practice_implicit_credit_events(source_request_id)
    """)


class ReviewConflict(ValueError):
    """A different tab or source changed this question since it was opened."""


def grade_answer_digest(answer: str) -> str:
    return hashlib.sha256(answer.strip().encode("utf-8")).hexdigest()


def grade_question_digest(entry: dict) -> str:
    # Bind to the fields given to the grader. Review scheduling alone does not
    # change the reference answer that was graded.
    fields = [str(entry.get(key) or "").strip() for key in ("question", "correct_answer", "explanation")]
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode("utf-8")).hexdigest()


_HIGH_TRUST_TIERS = frozenset({"exact", "math_verify", "sympy", "code_unit_test", "llm_strict"})
_EXTERNAL_FLASHCARD_SOURCES = frozenset({"anki_apkg", "anki_connect", "pocket_flashcard", "pocket_lan"})


def is_self_report_outcome(outcome: Mapping[str, Any] | None) -> bool:
    if not isinstance(outcome, Mapping):
        return False
    return (
        bool(outcome.get("self_report"))
        or outcome.get("trust_tier") == "L1_flashcard"
        or outcome.get("grading_tier") == "self_report"
        or str(outcome.get("source") or "") in _EXTERNAL_FLASHCARD_SOURCES
        or str(outcome.get("review_source") or "") in _EXTERNAL_FLASHCARD_SOURCES
    )


def is_high_trust_outcome(outcome: Mapping[str, Any] | None) -> bool:
    if not isinstance(outcome, Mapping) or is_self_report_outcome(outcome):
        return False
    return (
        str(outcome.get("grading_tier") or "") in _HIGH_TRUST_TIERS
        or str(outcome.get("trust_tier") or "") in _HIGH_TRUST_TIERS
    )


def _grading_tier_for(tok_meta: dict | None, correct: bool | None, self_report: bool) -> str:
    """Classify which grading tier produced a review verdict (Round 66 P0.1)."""
    if self_report:
        return "self_report"
    if tok_meta is not None:
        gmode = str(tok_meta.get("grading_mode") or "")
        if gmode == "code_unit_test":
            return "code_unit_test"
        if gmode == "symbolic_verified":
            return "math_verify"
        if gmode == "symbolic_partial":
            return "sympy"
        if gmode in {"ai_rubric_strict", "multimodal_rubric_strict"}:
            return "llm_strict"
        if gmode in {"ai_rubric", "multimodal_rubric"}:
            return "llm"
        return gmode or "llm"
    if correct is not None:
        return "exact"
    return "undetermined"


def _latest_pending_pass(conn: sqlite3.Connection, entry_id: int) -> dict | None:
    """Return the most recent non-undone event if it is an unconfirmed LLM pass."""
    row = conn.execute(
        """SELECT request_id, reviewed_at, outcome_json
        FROM practice_review_events
        WHERE entry_id=? AND undone_at IS NULL
        ORDER BY rowid DESC LIMIT 1""",
        (entry_id,),
    ).fetchone()
    if row is None:
        return None
    try:
        out = json.loads(row["outcome_json"] or "{}")
    except (TypeError, ValueError):
        return None
    if out.get("correct") is True and bool(out.get("pending_confirmation")):
        return {
            "request_id": str(row["request_id"]),
            "reviewed_at": float(row["reviewed_at"]),
            "outcome": out,
        }
    return None


def initialize_practice(conn: sqlite3.Connection) -> None:
    existing = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name='practice_review_state'"
    ).fetchone()
    nb_cols = {row[1] for row in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()}
    if nb_cols and "suppress_fsrs" not in nb_cols:
        conn.execute(
            "ALTER TABLE notebook_entries ADD COLUMN suppress_fsrs INTEGER NOT NULL DEFAULT 0"
        )
    insert_trig = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='trigger' AND name='practice_capture_insert'"
    ).fetchone()
    if insert_trig is not None and "suppress_fsrs" not in str(insert_trig[0] or ""):
        conn.execute("DROP TRIGGER IF EXISTS practice_capture_insert")
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS practice_review_state (
            entry_id INTEGER PRIMARY KEY REFERENCES notebook_entries(id) ON DELETE CASCADE,
            is_mistake INTEGER NOT NULL DEFAULT 1,
            first_wrong_at REAL NOT NULL,
            due_at REAL NOT NULL,
            interval_days REAL NOT NULL DEFAULT 1,
            ease REAL NOT NULL DEFAULT 2.5,
            stability REAL,
            difficulty REAL,
            card_state TEXT NOT NULL DEFAULT 'review',
            streak INTEGER NOT NULL DEFAULT 0,
            lapses INTEGER NOT NULL DEFAULT 0,
            review_count INTEGER NOT NULL DEFAULT 0,
            last_review_at REAL,
            version INTEGER NOT NULL DEFAULT 0,
            suspended INTEGER NOT NULL DEFAULT 0,
            effective_anchor_at REAL,
            last_explicit_stability REAL,
            consecutive_implicit_count INTEGER NOT NULL DEFAULT 0,
            fsrs_checkpoint_json TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_practice_due ON practice_review_state(due_at, entry_id);
        CREATE TABLE IF NOT EXISTS practice_review_events (
            request_id TEXT PRIMARY KEY,
            entry_id INTEGER NOT NULL REFERENCES notebook_entries(id) ON DELETE CASCADE,
            rating TEXT NOT NULL,
            answer TEXT NOT NULL,
            reviewed_at REAL NOT NULL,
            outcome_json TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_practice_history ON practice_review_events(entry_id, reviewed_at);
        CREATE TABLE IF NOT EXISTS practice_hint (
            entry_id INTEGER NOT NULL REFERENCES notebook_entries(id) ON DELETE CASCADE,
            level INTEGER NOT NULL CHECK(level BETWEEN 1 AND 3),
            content TEXT NOT NULL,
            created_at REAL NOT NULL,
            model TEXT NOT NULL DEFAULT '',
            prompt_version TEXT NOT NULL DEFAULT '',
            PRIMARY KEY(entry_id, level)
        );
        CREATE TABLE IF NOT EXISTS practice_hint_usage (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            entry_id INTEGER NOT NULL REFERENCES notebook_entries(id) ON DELETE CASCADE,
            level INTEGER NOT NULL,
            revealed INTEGER NOT NULL DEFAULT 0,
            requested_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_practice_hint_usage
            ON practice_hint_usage(entry_id, requested_at);
        CREATE TABLE IF NOT EXISTS practice_mastery_mark (
            entry_id INTEGER PRIMARY KEY REFERENCES notebook_entries(id) ON DELETE CASCADE,
            self_marked_mastered INTEGER NOT NULL DEFAULT 0,
            marked_at REAL
        );
        CREATE TABLE IF NOT EXISTS practice_blindspot_dismissals (
            tag_key TEXT PRIMARY KEY,
            tag TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT 'mastered',
            dismissed_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS practice_hint_state (
            entry_id INTEGER PRIMARY KEY REFERENCES notebook_entries(id) ON DELETE CASCADE,
            hint_level_used INTEGER NOT NULL DEFAULT 0,
            hint_used_at REAL,
            answer_revealed INTEGER NOT NULL DEFAULT 0,
            answer_revealed_at REAL
        );
        CREATE TABLE IF NOT EXISTS practice_imports (
            token TEXT PRIMARY KEY,
            filename TEXT NOT NULL,
            target TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at REAL NOT NULL,
            result_json TEXT
        );
        CREATE TABLE IF NOT EXISTS practice_anki_sources (
            entry_id INTEGER PRIMARY KEY REFERENCES notebook_entries(id) ON DELETE CASCADE,
            deck_name TEXT NOT NULL,
            citation TEXT NOT NULL,
            source TEXT NOT NULL,
            sync_key TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS practice_appeals (
            id TEXT PRIMARY KEY,
            entry_id INTEGER NOT NULL REFERENCES notebook_entries(id) ON DELETE CASCADE,
            review_request_id TEXT NOT NULL DEFAULT '',
            original_answer TEXT NOT NULL DEFAULT '',
            original_rating TEXT NOT NULL DEFAULT '',
            original_correct INTEGER,
            original_outcome_json TEXT NOT NULL DEFAULT '{}',
            reason TEXT NOT NULL DEFAULT 'other',
            note TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open',
            created_at REAL NOT NULL,
            resolved_at REAL
        );
        CREATE INDEX IF NOT EXISTS idx_practice_appeals_entry
            ON practice_appeals(entry_id, created_at DESC);
        CREATE TABLE IF NOT EXISTS practice_grade_tokens (
            grade_token TEXT PRIMARY KEY,
            entry_id INTEGER NOT NULL REFERENCES notebook_entries(id) ON DELETE CASCADE,
            passed INTEGER NOT NULL,
            score_ratio REAL NOT NULL DEFAULT 0.0,
            transcribed_text TEXT NOT NULL DEFAULT '',
            grading_mode TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL,
            consumed_at REAL
        );
        CREATE INDEX IF NOT EXISTS idx_practice_grade_tokens_entry
            ON practice_grade_tokens(entry_id, created_at DESC);
        -- Round 66 P0.1: recall-first draft verdicts (deterministic only) awaiting the next save.
        CREATE TABLE IF NOT EXISTS practice_recall_drafts (
            entry_id INTEGER PRIMARY KEY REFERENCES notebook_entries(id) ON DELETE CASCADE,
            draft TEXT NOT NULL DEFAULT '',
            verdict TEXT NOT NULL DEFAULT 'undetermined',
            matched_key TEXT,
            created_at REAL NOT NULL,
            consumed_at REAL
        );
        -- Round 66 P0.1: re-phrased stems for delayed confirmation of LLM-only passes.
        CREATE TABLE IF NOT EXISTS practice_confirmation_prompts (
            entry_id INTEGER NOT NULL REFERENCES notebook_entries(id) ON DELETE CASCADE,
            source_request_id TEXT NOT NULL,
            question TEXT NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY(entry_id, source_request_id)
        );
        CREATE TABLE IF NOT EXISTS practice_attempt_artifacts (
            artifact_id TEXT PRIMARY KEY,
            entry_id INTEGER NOT NULL,
            request_id TEXT NOT NULL DEFAULT '',
            owner_id TEXT NOT NULL DEFAULT 'local',
            workspace_id TEXT NOT NULL DEFAULT '',
            grading_mode TEXT NOT NULL DEFAULT '',
            score_earned REAL,
            score_max REAL,
            score_ratio REAL,
            earliest_error_step INTEGER,
            earliest_error_text TEXT NOT NULL DEFAULT '',
            error_category TEXT NOT NULL DEFAULT '',
            bug_tag TEXT NOT NULL DEFAULT '',
            misconception_code TEXT NOT NULL DEFAULT '',
            feedback_summary TEXT NOT NULL DEFAULT '',
            transcribed_steps_json TEXT NOT NULL DEFAULT '[]',
            step_verdicts_json TEXT NOT NULL DEFAULT '[]',
            rubric_items_json TEXT NOT NULL DEFAULT '[]',
            scratchpad_images_json TEXT NOT NULL DEFAULT '[]',
            created_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_aa_entry_time
            ON practice_attempt_artifacts(entry_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_aa_request
            ON practice_attempt_artifacts(request_id);
        CREATE TRIGGER IF NOT EXISTS practice_capture_insert
        AFTER INSERT ON notebook_entries
        WHEN NEW.is_correct = 0 AND COALESCE(NEW.result, '') != 'ungraded' AND COALESCE(NEW.suppress_fsrs, 0) = 0
        BEGIN
            INSERT INTO practice_review_state(entry_id, first_wrong_at, due_at)
            SELECT NEW.id, NEW.created_at, NEW.created_at + 86400
            WHERE NOT EXISTS(SELECT 1 FROM practice_review_state WHERE entry_id=NEW.id);
        END;
        CREATE TRIGGER IF NOT EXISTS practice_invalidate_question
        AFTER UPDATE OF question, options_json, correct_answer ON notebook_entries
        WHEN OLD.question != NEW.question OR OLD.options_json != NEW.options_json OR OLD.correct_answer != NEW.correct_answer
        BEGIN
            UPDATE practice_review_state SET version=version+1 WHERE entry_id=NEW.id;
        END;
        DROP TRIGGER IF EXISTS practice_capture_update;
        CREATE TRIGGER practice_capture_update
        AFTER UPDATE OF is_correct, result, suppress_fsrs ON notebook_entries
        WHEN NEW.is_correct = 0 AND COALESCE(NEW.result, '') != 'ungraded' AND COALESCE(NEW.suppress_fsrs, 0) = 0
        BEGIN
            INSERT INTO practice_review_state(entry_id, first_wrong_at, due_at)
            SELECT NEW.id, NEW.updated_at, NEW.updated_at + 86400
            WHERE NOT EXISTS(SELECT 1 FROM practice_review_state WHERE entry_id=NEW.id);
            UPDATE practice_review_state SET
                first_wrong_at = CASE WHEN is_mistake=0 THEN NEW.updated_at ELSE first_wrong_at END,
                is_mistake = 1,
                due_at = NEW.updated_at + 86400, interval_days = 1, streak = 0,
                version = version + 1
            WHERE entry_id = NEW.id AND (OLD.is_correct = 1 OR OLD.result = 'ungraded' OR COALESCE(OLD.suppress_fsrs, 0) != 0);
        END;
    """)
    if not existing:
        # Additive migration: original IDs, answers, timestamps and categories stay intact.
        conn.execute("""
            INSERT OR IGNORE INTO practice_review_state(entry_id, first_wrong_at, due_at)
            SELECT id, created_at, created_at + 86400 FROM notebook_entries
            WHERE is_correct = 0 AND COALESCE(result, '') != 'ungraded' AND COALESCE(suppress_fsrs, 0) = 0
        """)
    _ensure_review_event_hint_columns(conn)
    _ensure_grade_token_columns(conn)
    _ensure_review_state_columns(conn)
    ensure_implicit_credit_schema(conn)
    conn.executescript("""
        CREATE INDEX IF NOT EXISTS idx_pre_history_page
            ON practice_review_events(undone_at, reviewed_at DESC, request_id);
        CREATE INDEX IF NOT EXISTS idx_pre_session_run
            ON practice_review_events(session_run_id, reviewed_at);
        CREATE INDEX IF NOT EXISTS idx_pre_misconception
            ON practice_review_events(misconception_code, reviewed_at);
        CREATE INDEX IF NOT EXISTS idx_pre_entry_live
            ON practice_review_events(entry_id, undone_at, reviewed_at DESC);
    """)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS lucern_store_versions (
            feature TEXT PRIMARY KEY,
            version INTEGER NOT NULL
        )"""
    )
    ver_cols = {
        str(r[1])
        for r in conn.execute("PRAGMA table_info(lucern_store_versions)").fetchall()
    }
    if {"feature", "version"}.issubset(ver_cols):
        if "updated_at" in ver_cols:
            conn.execute(
                """INSERT INTO lucern_store_versions (feature, version, updated_at)
                   VALUES ('practice_attempt_archive', 1, ?)
                   ON CONFLICT(feature) DO UPDATE SET version = excluded.version, updated_at = excluded.updated_at""",
                (time.time(),),
            )
        else:
            conn.execute(
                """INSERT INTO lucern_store_versions (feature, version)
                   VALUES ('practice_attempt_archive', 1)
                   ON CONFLICT(feature) DO UPDATE SET version = excluded.version"""
            )
    # T14: an interrupted derivation is durable, so it lives in the same DB as
    # the review state and survives a restart, not just a re-render.
    _drafts.initialize_drafts(conn)
    from .feedback_engine import initialize_feedback_tables

    initialize_feedback_tables(conn)
    from .fsrs_optimizer_local import ensure_hard_misuse_remedy_tables

    ensure_hard_misuse_remedy_tables(conn)


_CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
              "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_NATURAL_SPLIT = re.compile(r"(\d+|[零〇一二三四五六七八九十百两]+)")


def _cn_number(text: str) -> int:
    """Small Chinese numeral reader (covers 一…九十九; 百 is treated as 100)."""
    if not text:
        return 0
    if "百" in text:
        head, _, tail = text.partition("百")
        hundreds = _cn_number(head) if head else 1
        return hundreds * 100 + (_cn_number(tail) if tail else 0)
    if "十" in text:
        head, _, tail = text.partition("十")
        tens = _cn_number(head) if head else 1
        ones = _cn_number(tail) if tail else 0
        return tens * 10 + ones
    if len(text) == 1:
        return _CN_DIGITS.get(text, 0)
    # 「二三」 is not a standard number; keep the last digit rather than guessing.
    return _CN_DIGITS.get(text[-1], 0)


def _natural_key(label: str, index: int) -> tuple:
    """Sort 「第一章 / 第十章 / §1.10 / §2.1」 by value, not by codepoint.

    A label with no number has no meaningful order, so it keeps its original
    order and sits after every numbered label: (1, index, label) sorts after
    (0, tokens, index) because the leading flag differs first.
    """
    tokens: list[tuple[int, object]] = []
    for part in _NATURAL_SPLIT.split(label):
        if not part:
            continue
        if part.isdigit():
            tokens.append((0, int(part)))
        elif all(char in _CN_DIGITS or char == "十" or char == "百" for char in part):
            tokens.append((0, _cn_number(part)))
        else:
            tokens.append((1, part))
    numbered = any(kind == 0 for kind, _ in tokens)
    return (0, tokens, index) if numbered else (1, index, label)


class _ImportMatches:
    """Use identical key precedence at preview time and inside the write transaction."""

    def __init__(self, conn: sqlite3.Connection):
        from deeptutor.services.practice.sync_identity import entry_sync_key, legacy_sync_key

        self.by_key = {}
        self.by_guid = {}
        self.by_import = {}
        self.by_question = {}
        cols = {row[1] for row in conn.execute("PRAGMA table_info(notebook_entries)")}
        extra = [c for c in ("sync_entity_id", "sync_legacy_prefix") if c in cols]
        select_cols = ", ".join(
            ["id", "origin_type", "origin_ref", "turn_id", "question_id", "question", *extra]
        )
        for row in conn.execute(f"SELECT {select_cols} FROM notebook_entries"):
            item = dict(row)
            external = (
                item["origin_type"] == "external_import"
                and item["origin_ref"] == "practice-import"
                and not item["turn_id"]
            )
            key = entry_sync_key(item)
            aliases = {key, legacy_sync_key(item)}
            if item.get("sync_legacy_prefix") is not None:
                aliases.add(legacy_sync_key(dict(item, question=item["sync_legacy_prefix"])))
            self.add(item["id"], key, item["question_id"], external, aliases=aliases)

    def add(
        self,
        entry_id: int,
        key: str,
        question_id: str,
        external: bool,
        *,
        aliases: set[str] | None = None,
    ) -> None:
        value = (entry_id, key)
        for alias in aliases or (key,):
            self.by_key.setdefault(alias, value)
            self.by_guid.setdefault("lc_" + alias[:16], value)
        if question_id:
            self.by_question.setdefault(question_id, value)
            if external:
                self.by_import.setdefault(question_id, value)

    def lookup(self, question: dict) -> tuple[int, str] | None:
        qid = question.get("question_id")
        return (
            self.by_key.get(question.get("lucern_sync_key"))
            or self.by_guid.get(question.get("anki_guid"))
            or self.by_import.get(qid)
            or self.by_question.get(qid)
        )


class PracticeStore:
    def __init__(self, db_path: Path):
        self.db_path = db_path

    @contextmanager
    def connect(self):
        conn = connect_sqlite(self.db_path, timeout=30.0, row_factory=sqlite3.Row)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    @staticmethod
    @staticmethod
    def _scope(
        session_ids: list[str] | None,
        allowed_material_ids: set[str] | None = None,
        *,
        conn: sqlite3.Connection | None = None,
        include_paper_digests: bool = False,
        scope_filter: Any | None = None,
    ) -> tuple[str, list]:
        # Independent imports/document questions have no chat to delete. They
        # stay visible in the global bank, while an explicit course/session
        # scope continues to select conversation-backed entries only.
        from deeptutor.multi_user.learning_access import notebook_entry_acl_sql

        assigned = assigned_reading_material_ids()
        if assigned is not None:
            allowed_material_ids = (
                assigned
                if allowed_material_ids is None
                else assigned.intersection(allowed_material_ids)
            )
        acl, params = notebook_entry_acl_sql(allowed_material_ids, alias="n")
        sql = "(n.session_id IS NULL OR s.deleted_at IS NULL)" + acl
        if not include_paper_digests and conn is not None:
            from .learner_model import exclude_paper_fsrs_entry_sql

            sql += f" AND {exclude_paper_fsrs_entry_sql(conn, alias='n')}"
        if scope_filter is not None and conn is not None:
            from .taxonomy import build_taxonomy_scope_sql

            scope_sql, scope_params = build_taxonomy_scope_sql(conn, scope_filter, alias="n")
            if scope_sql:
                sql += scope_sql
                params.extend(scope_params)
        if session_ids is not None:
            sql += " AND n.session_id IN (" + (",".join("?" for _ in session_ids) or "NULL") + ")"
            params.extend(session_ids)
        return sql, params

    # ---- T14 drafts --------------------------------------------------------
    def draft(self, scope: str, key: str) -> dict | None:
        with self.connect() as conn:
            return _drafts.read_draft(conn, scope, key)

    def save_draft(self, scope: str, key: str, payload: dict, status: str = "", expected_updated_at: float | None = None) -> dict:
        with self.connect() as conn:
            return _drafts.save_draft(conn, scope, key, payload, status, expected_updated_at=expected_updated_at)

    def delete_draft(self, scope: str, key: str) -> bool:
        with self.connect() as conn:
            return _drafts.delete_draft(conn, scope, key)

    def list_drafts(self, scope: str, limit: int = 200) -> list[dict]:
        with self.connect() as conn:
            return _drafts.list_drafts(conn, scope, limit)

    def overview(
        self,
        timezone: str,
        session_ids: list[str] | None = None,
        now: float | None = None,
        *,
        allowed_material_ids: set[str] | None = None,
        scope_filter: Any | None = None,
    ) -> dict:
        now = time.time() if now is None else validate_review_time(now)
        start, end = day_bounds(timezone, now)
        with self.connect() as conn:
            scope, params = self._scope(
                session_ids,
                allowed_material_ids,
                conn=conn,
                scope_filter=scope_filter,
            )
            row = conn.execute(
                f"""
                SELECT COUNT(*) AS total,
                    COALESCE(SUM(r.is_mistake = 1), 0) AS mistakes,
                    COALESCE(SUM((NOT {_IS_UNSEEN_BANK_SQL}) AND {_DUE_AT_SQL} <= ?), 0) AS due,
                    COALESCE(SUM((NOT {_IS_UNSEEN_BANK_SQL}) AND {_DUE_AT_SQL} <= ?), 0) AS overdue,
                    COALESCE(SUM(CASE WHEN {_IS_UNSEEN_BANK_SQL} THEN 1 ELSE 0 END), 0) AS unseen_bank_total,
                    MIN(CASE WHEN NOT {_IS_UNSEEN_BANK_SQL} THEN {_DUE_AT_SQL} ELSE NULL END) AS next_due_at
                FROM notebook_entries n LEFT JOIN sessions s ON s.id = n.session_id
                LEFT JOIN practice_review_state r ON r.entry_id = n.id
                WHERE {scope}
                  AND COALESCE(r.suspended, 0) = 0
            """,  # nosec B608 - fixed scope SQL; values bound
                [now, start, *params],
            ).fetchone()  # nosec B608 - bound scope values
            completed = conn.execute(
                f"""
                SELECT COUNT(DISTINCT e.entry_id) FROM practice_review_events e
                JOIN notebook_entries n ON n.id = e.entry_id LEFT JOIN sessions s ON s.id = n.session_id
                WHERE e.reviewed_at >= ? AND e.reviewed_at < ?
                  AND e.undone_at IS NULL
                  AND COALESCE(e.is_cram, 0) = 0
                  AND {scope}
            """,  # nosec B608 - fixed scope SQL; values bound
                [start, end, *params],
            ).fetchone()[0]  # nosec B608
            new_completed_today = conn.execute(
                f"""
                SELECT COUNT(DISTINCT e.entry_id) FROM practice_review_events e
                JOIN notebook_entries n ON n.id = e.entry_id LEFT JOIN sessions s ON s.id = n.session_id
                WHERE e.reviewed_at >= ? AND e.reviewed_at < ?
                  AND e.undone_at IS NULL
                  AND COALESCE(e.is_cram, 0) = 0
                  AND e.prev_state_json IS NULL
                  AND (n.origin_type = 'external_import' OR n.source = 'import')
                  AND {scope}
            """,  # nosec B608 - fixed scope SQL; values bound
                [start, end, *params],
            ).fetchone()[0]  # nosec B608
            from deeptutor.multi_user.learning_access import notebook_entry_material_sql

            effective_mid = notebook_entry_material_sql("n")
            due_rows = conn.execute(
                f"""
                SELECT ({effective_mid}) AS material_id, {_DUE_AT_SQL} AS effective_due, r.interval_days, r.stability, r.difficulty, r.card_state, r.last_review_at,
                       r.effective_anchor_at, COALESCE(r.review_count, 0) AS review_count
                FROM notebook_entries n LEFT JOIN sessions s ON s.id = n.session_id
                LEFT JOIN practice_review_state r ON r.entry_id = n.id
                WHERE (NOT {_IS_UNSEEN_BANK_SQL})
                  AND {_DUE_AT_SQL} <= ?
                  AND {scope}
                  AND COALESCE(r.suspended, 0) = 0
                """,  # nosec B608 - fixed scope SQL; values bound
                [now, *params],
            ).fetchall()
            unseen_rows = conn.execute(
                f"""SELECT ({effective_mid}) AS material_id FROM notebook_entries n
                LEFT JOIN sessions s ON s.id=n.session_id LEFT JOIN practice_review_state r ON r.entry_id=n.id
                WHERE {_IS_UNSEEN_BANK_SQL} AND {scope} AND COALESCE(r.suspended,0)=0""",  # nosec B608
                params,
            ).fetchall()
        target = load_study_target(timezone=timezone, now=now)
        global_overview_only = bool(target.get("overview_only_no_debt", False))
        overview_mids = set(target.get("overview_only_material_ids") or [])
        exam_mids = set(target.get("active_exam_material_ids") or [])

        def _is_suppressed_mid(mid):
            return mid in overview_mids or (global_overview_only and mid not in exam_mids)

        active_due_rows = [
            dict(row) for row in due_rows if not _is_suppressed_mid(row["material_id"])
        ]
        suppressed_due_count = len(due_rows) - len(active_due_rows)
        active_unseen_total = sum(not _is_suppressed_mid(row["material_id"]) for row in unseen_rows)
        effective_overview_only = global_overview_only and not (
            active_due_rows or active_unseen_total
        )
        daily_budget = int(target["daily_budget"])
        new_cards_per_day = int(target.get("new_cards_per_day", 15))
        extra_new_today = int(target.get("extra_new_today", 0))
        days_to_exam = target["days_to_exam"]
        reviewed_due: list[float] = []
        if active_due_rows:
            from .fsrs_optimizer_local import get_active_fsrs_weights

            weights = get_active_fsrs_weights(self.db_path)
            r_values = [compute_card_retrievability(drow, now, weights=weights) for drow in active_due_rows]
            # Retain the old priority statistics for API consumers, but report recall
            # separately. A never-reviewed card gets 1.0 from the scheduler by design.
            reviewed_due = [
                value
                for state, value in zip(active_due_rows, r_values, strict=True)
                if has_review_history(state)
            ]
            avg_r = round(sum(r_values) / len(r_values), 3)
            # Rescuing up to `daily_budget` highest-retrievability due cards lifts their retention to ~96%.
            rescued_n = min(len(r_values), daily_budget)
            sorted_r = sorted(r_values, reverse=True)
            projected_vals = [0.96] * rescued_n + sorted_r[rescued_n:]
            proj_r = round(max(avg_r, sum(projected_vals) / len(projected_vals)), 3)
        else:
            avg_r = 1.0
            proj_r = 1.0
        row_dict = dict(row)
        unseen_bank_total = active_unseen_total
        row_dict["unseen_bank_total"] = unseen_bank_total
        new_done_cnt = int(new_completed_today or 0)

        # Round 69 P0.1 (Q3): Anki V3 Workload-Protected New Quota (suppressed under pure L0 zero-debt)
        if effective_overview_only:
            auto_new_cap = 0
            new_available = 0
            new_throttled_by_reviews = False
            reported_due = 0
            reported_overdue = 0
        else:
            reported_due = len(active_due_rows)
            reported_overdue = sum(
                1 for d in active_due_rows if float(d.get("effective_due") or 0.0) <= start
            )
            auto_new_cap = max(0, min(new_cards_per_day, daily_budget - reported_due))
            total_new_allowance = auto_new_cap + extra_new_today
            new_available = min(unseen_bank_total, max(0, total_new_allowance - new_done_cnt))
            new_throttled_by_reviews = bool(
                unseen_bank_total > 0
                and new_cards_per_day > new_done_cnt
                and reported_due >= daily_budget
                and extra_new_today == 0
            )

        if days_to_exam is not None and days_to_exam >= 1 and reported_due > 0:
            capacity = max(1, days_to_exam) * daily_budget
            pre_exam_coverage_pct = round(min(100.0, (capacity / reported_due) * 100.0), 1)
        else:
            pre_exam_coverage_pct = 100.0
        return {
            **row_dict,
            "due": reported_due,
            "overdue": reported_overdue,
            "suppressed_due_count": suppressed_due_count,
            "reviewed_today": completed,
            "new_cards_per_day": new_cards_per_day,
            "new_completed_today": new_done_cnt,
            "extra_new_today": extra_new_today,
            "new_available": new_available,
            "new_throttled_by_reviews": new_throttled_by_reviews,
            "day_end": end,
            "timezone": timezone,
            "avg_retrievability": avg_r,
            "projected_retrievability": proj_r,
            "reviewed_due_count": len(reviewed_due),
            "reviewed_due_retrievability": (
                sum(reviewed_due) / len(reviewed_due) if reviewed_due else None
            ),
            "exam_date": target["exam_date"],
            "exam_source": target["exam_source"],
            "days_to_exam": days_to_exam,
            "daily_budget": daily_budget,
            "desired_retention": target["desired_retention"],
            "pre_exam_coverage_pct": pre_exam_coverage_pct,
            "overview_only_no_debt": effective_overview_only,
            "active_goal_tier": target.get("active_goal_tier"),
        }

    def defer_due(
        self,
        days: int,
        session_ids: list[str] | None = None,
        now: float | None = None,
        *,
        allowed_material_ids: set[str] | None = None,
    ) -> int:
        """Push every currently-due mistake forward by ``days`` days.

        "暂缓到明天" must move the *due* rows only: a card that is not due yet
        keeps its own schedule. Returns how many rows moved.
        """
        now = time.time() if now is None else validate_review_time(now)
        with self.connect() as conn:
            scope, params = self._scope(session_ids, allowed_material_ids, conn=conn)
            rows = conn.execute(
                f"""
                SELECT n.id FROM notebook_entries n
                LEFT JOIN sessions s ON s.id = n.session_id
                LEFT JOIN practice_review_state r ON r.entry_id = n.id
                WHERE (NOT {_IS_UNSEEN_BANK_SQL}) AND {_DUE_AT_SQL} <= ? AND {scope} AND COALESCE(r.suspended, 0) = 0
                """,  # nosec B608 - fixed scope SQL
                [now, *params],
            ).fetchall()
            moved = 0
            for row in rows:
                conn.execute(
                    "UPDATE practice_review_state SET due_at = COALESCE(due_at, ?) + ?, "
                    "version = COALESCE(version, 0) + 1 WHERE entry_id = ?",
                    (now, days * 86400, row[0]),
                )
                moved += 1
            return moved

    def analytics(
        self,
        timezone: str,
        days: int = 30,
        session_ids: list[str] | None = None,
        now: float | None = None,
        *,
        allowed_material_ids: set[str] | None = None,
        scope_filter: Any | None = None,
    ) -> dict:
        from .analytics import analytics

        with self.connect() as conn:
            scope, params = self._scope(
                session_ids,
                allowed_material_ids,
                conn=conn,
                scope_filter=scope_filter,
            )
            return analytics(
                conn, timezone, days, time.time() if now is None else now, scope, params
            )

    @staticmethod
    def _interleave_by_topic(
        candidates: list[tuple[int, str]],
        limit: int,
        last_topic: str = "",
    ) -> tuple[list[int], str]:
        selected: list[int] = []
        remaining = list(candidates)
        cur_last = last_topic
        while remaining and len(selected) < limit:
            pick_idx = 0
            if cur_last:
                for idx, cand in enumerate(remaining):
                    if cand[1] and cand[1] != cur_last:
                        pick_idx = idx
                        break
            chosen = remaining.pop(pick_idx)
            selected.append(chosen[0])
            if chosen[1]:
                cur_last = chosen[1]
        return selected, cur_last

    def new_bank_queue(
        self,
        timezone: str,
        session_ids: list[str] | None = None,
        category_id: int | None = None,
        limit: int = 15,
        now: float | None = None,
        *,
        last_topic: str = "",
        allowed_material_ids: set[str] | None = None,
        scope_filter: Any | None = None,
    ) -> list[int]:
        """Round 69 P0.1 (Q3): Return paced unseen bank items interleaved across fine-grained KCs."""
        now = time.time() if now is None else validate_review_time(now)
        ov = self.overview(
            timezone,
            session_ids=session_ids,
            now=now,
            allowed_material_ids=allowed_material_ids,
            scope_filter=scope_filter,
        )
        cap = min(max(0, int(limit)), int(ov.get("new_available") or 0))
        if cap <= 0:
            return []
        target = load_study_target(timezone=timezone, now=now)
        global_overview_only = bool(target.get("overview_only_no_debt", False))
        overview_only_mids = set(target.get("overview_only_material_ids") or [])
        active_exam_mids = set(target.get("active_exam_material_ids") or [])
        fetch_cap = max(cap * 8, 120)
        with self.connect() as conn:
            scope, params = self._scope(
                session_ids,
                allowed_material_ids,
                conn=conn,
                scope_filter=scope_filter,
            )
            if category_id is not None:
                scope += " AND EXISTS(SELECT 1 FROM notebook_entry_categories c WHERE c.entry_id=n.id AND c.category_id=?)"
                params.append(category_id)
            rows = conn.execute(
                f"""
                SELECT n.id, n.knowledge_point_id, n.section_title, n.created_at,
                       COALESCE(n.material_id, '') AS material_id
                FROM notebook_entries n LEFT JOIN sessions s ON s.id=n.session_id
                LEFT JOIN practice_review_state r ON r.entry_id=n.id
                WHERE {_IS_UNSEEN_BANK_SQL} AND {scope} AND COALESCE(r.suspended, 0) = 0
                ORDER BY n.created_at ASC, n.id ASC LIMIT ?
                """,  # nosec B608
                [*params, fetch_cap],
            ).fetchall()
        if not rows:
            return []
        # Round-robin bucket across distinct KC topics before greedy interleaving so large single-topic
        # blocks at the top of an imported file never monopolize all `cap` slots.
        buckets: dict[str, list[int]] = {}
        topic_order: list[str] = []
        for r in rows:
            row_mid = str(r["material_id"] or "").strip()
            if allowed_material_ids is not None and row_mid and row_mid not in allowed_material_ids:
                continue
            if row_mid and row_mid in overview_only_mids:
                continue
            if global_overview_only and (not row_mid or row_mid not in active_exam_mids):
                continue
            tkey = (
                str(r["knowledge_point_id"] or "").strip()
                or str(r["section_title"] or "").strip()
                or f"__id_{r['id']}"
            ).casefold()
            if tkey not in buckets:
                buckets[tkey] = []
                topic_order.append(tkey)
            buckets[tkey].append(int(r["id"]))
        spread: list[tuple[int, str]] = []
        still = True
        while still and len(spread) < fetch_cap:
            still = False
            for tkey in topic_order:
                if buckets[tkey]:
                    still = True
                    spread.append((buckets[tkey].pop(0), tkey))
        picked, _ = self._interleave_by_topic(spread, cap, last_topic=last_topic)
        return picked

    def queue(
        self,
        timezone: str,
        session_ids: list[str] | None = None,
        category_id: int | None = None,
        limit: int = 20,
        now: float | None = None,
        *,
        due_only: bool = False,
        allow_manual_review_override: bool = False,
        allowed_material_ids: set[str] | None = None,
        scope_filter: Any | None = None,
    ) -> list[int]:
        now = time.time() if now is None else validate_review_time(now)
        day_bounds(timezone, now)
        overview_only_mids: set[str] = set()
        active_exam_mids: set[str] = set()
        global_overview_only = False
        if not allow_manual_review_override:
            target = load_study_target(timezone=timezone, now=now)
            global_overview_only = bool(target.get("overview_only_no_debt", False))
            overview_only_mids = set(target.get("overview_only_material_ids") or [])
            active_exam_mids = set(target.get("active_exam_material_ids") or [])
            if global_overview_only and not active_exam_mids:
                return []
        candidate_limit = max(int(limit) * 4, 80)
        with self.connect() as conn:
            scope, params = self._scope(
                session_ids,
                allowed_material_ids,
                conn=conn,
                scope_filter=scope_filter,
            )
            if category_id is not None:
                scope += " AND EXISTS(SELECT 1 FROM notebook_entry_categories c WHERE c.entry_id=n.id AND c.category_id=?)"
                params.append(category_id)
            rows = conn.execute(
                f"""
                SELECT n.id, n.knowledge_point_id, n.section_title, n.material_title,
                       COALESCE(n.material_id, '') AS material_id,
                       {_DUE_AT_SQL} AS effective_due,
                       r.interval_days, r.stability, r.difficulty, r.card_state,
                       r.last_review_at, r.effective_anchor_at, r.is_mistake, r.lapses,
                       COALESCE(r.review_count, 0) AS review_count
                FROM notebook_entries n LEFT JOIN sessions s ON s.id=n.session_id
                LEFT JOIN practice_review_state r ON r.entry_id=n.id
                WHERE (NOT {_IS_UNSEEN_BANK_SQL})
                  AND {_DUE_AT_SQL} <= ? AND {scope} AND COALESCE(r.suspended, 0) = 0
                ORDER BY CASE WHEN COALESCE(r.review_count, 0) > 0 THEN 0 ELSE 1 END,
                         effective_due, n.id LIMIT ?
            """,  # nosec B608 - fixed scope SQL; values bound
                [now, *params, candidate_limit],
            ).fetchall()  # nosec B608

        # Round 69 P0.1 (Q3): Fix priority inversion!
        # Tier 0: Cards with real review history (`review_count > 0`) ranked by FSRS salvageability
        #         near the forgetting cliff (`-round(r_val, 4)`).
        # Tier 1: Active unreviewed due items (`review_count == 0`, e.g. lesson / auto-enqueued cards)
        #         so unreviewed R=1.0 cards NEVER starve real decaying FSRS reviews!
        from .fsrs_optimizer_local import get_active_fsrs_weights

        weights = get_active_fsrs_weights(self.db_path)
        ranked: list[tuple[int, float, float, int, str]] = []
        for row in rows:
            item = dict(row)
            row_mid = str(item.get("material_id") or "").strip()
            if allowed_material_ids is not None and row_mid and row_mid not in allowed_material_ids:
                continue
            if not allow_manual_review_override:
                # R23-LOW-03: Per-material L0/L2 coexistence:
                # - Cards explicitly belonging to an L0 material are always zero-debt.
                # - Under global L0, cards belonging to an active L1..L4 exam material still surface.
                if row_mid and row_mid in overview_only_mids:
                    continue
                if global_overview_only and (not row_mid or row_mid not in active_exam_mids):
                    continue
            rev_cnt = int(item.get("review_count") or 0)
            tier = 0 if rev_cnt > 0 else 1
            r_val = compute_card_retrievability(item, now, weights=weights)
            topic_key = (
                str(item.get("knowledge_point_id") or "").strip()
                or str(item.get("section_title") or "").strip()
            ).casefold()
            ranked.append(
                (
                    tier,
                    -round(r_val, 4) if tier == 0 else 0.0,
                    float(item.get("effective_due") or 0.0),
                    int(item["id"]),
                    topic_key,
                )
            )
        ranked.sort(key=lambda tup: (tup[0], tup[1], tup[2], tup[3]))

        reviewed = [(eid, topic) for tier, _, _, eid, topic in ranked if tier == 0]
        unreviewed = [(eid, topic) for tier, _, _, eid, topic in ranked if tier == 1]
        selected, last_topic = self._interleave_by_topic(reviewed, limit)
        first_reviews, last_topic = self._interleave_by_topic(unreviewed, limit - len(selected), last_topic)
        selected.extend(first_reviews)

        if not due_only and len(selected) < limit:
            remaining_slots = limit - len(selected)
            new_ids = self.new_bank_queue(
                timezone,
                session_ids=session_ids,
                category_id=category_id,
                limit=remaining_slots,
                now=now,
                last_topic=last_topic,
                allowed_material_ids=allowed_material_ids,
                scope_filter=scope_filter,
            )
            seen = set(selected)
            for nid in new_ids:
                if nid not in seen and len(selected) < limit:
                    seen.add(nid)
                    selected.append(nid)
        return selected

    def state(self, entry_id: int) -> dict:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM practice_review_state WHERE entry_id=?", (entry_id,)
            ).fetchone()
        return (
            dict(row)
            if row
            else {
                "entry_id": entry_id,
                "is_mistake": 0,
                "version": 0,
                "review_count": 0,
                "interval_days": 1,
                "stability": None,
                "difficulty": None,
                "card_state": "new",
                "due_at": None,
            }
        )

    def states_batch(self, entry_ids: list[int]) -> dict[int, dict]:
        clean_ids = [int(eid) for eid in dict.fromkeys(entry_ids)]
        if not clean_ids:
            return {}
        ph = ",".join("?" for _ in clean_ids)
        with self.connect() as conn:
            found = {
                int(row["entry_id"]): dict(row)
                for row in conn.execute(
                    f"SELECT * FROM practice_review_state WHERE entry_id IN ({ph})",  # nosec B608
                    clean_ids,
                ).fetchall()
            }
        return {
            eid: found.get(
                eid,
                {
                    "entry_id": eid,
                    "is_mistake": 0,
                    "version": 0,
                    "review_count": 0,
                    "interval_days": 1,
                    "stability": None,
                    "difficulty": None,
                    "card_state": "new",
                    "due_at": None,
                },
            )
            for eid in clean_ids
        }

    def is_visible(self, entry_id: int) -> bool:
        with self.connect() as conn:
            return (
                conn.execute(
                    """SELECT 1 FROM notebook_entries n LEFT JOIN sessions s ON s.id=n.session_id
                WHERE n.id=? AND (n.session_id IS NULL OR s.deleted_at IS NULL)""",
                    (entry_id,),
                ).fetchone()
                is not None
            )

    def grade_recall_draft(
        self, entry_id: int, draft: str, now: float | None = None
    ) -> dict:
        """Deterministically evaluate a pre-choice recall draft without any LLM call (R66 Q4 + Q17)."""
        from .grading import match_draft_to_options
        from .misconceptions import lookup_distractor_misconception

        now = time.time() if now is None else now
        with self.connect() as conn:
            initialize_practice(conn)
            nb_cols = {
                str(r[1])
                for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
            }
            opt_subj_sql = (
                "COALESCE(n.subject_id, '') AS subject_id,"
                if "subject_id" in nb_cols
                else "'' AS subject_id,"
            )
            opt_kp_sql = (
                "COALESCE(n.knowledge_point_id, '') AS knowledge_point_id"
                if "knowledge_point_id" in nb_cols
                else "'' AS knowledge_point_id"
            )
            row = conn.execute(
                f"""SELECT n.question, n.options_json, n.correct_answer, n.explanation,
                          n.question_type, n.material_title, n.section_title,
                          {opt_subj_sql} {opt_kp_sql}
                FROM notebook_entries n LEFT JOIN sessions s ON s.id=n.session_id
                WHERE n.id=? AND (n.session_id IS NULL OR s.deleted_at IS NULL)""",  # nosec B608
                (entry_id,),
            ).fetchone()
            if row is None:
                raise LookupError("Question not found")
            try:
                options = json.loads(row["options_json"] or "{}")
            except (TypeError, ValueError):
                options = {}
            expected_raw = str(row["correct_answer"] or "").strip()
            correct_keys = {
                part.strip().upper()
                for part in re.split(r"[,;，；\s]+", expected_raw)
                if part.strip()
            }
            res = match_draft_to_options(draft, options if isinstance(options, dict) else {}, correct_keys)
            conn.execute(
                """INSERT INTO practice_recall_drafts(entry_id, draft, verdict, matched_key, created_at, consumed_at)
                VALUES (?, ?, ?, ?, ?, NULL)
                ON CONFLICT(entry_id) DO UPDATE SET
                    draft=excluded.draft,
                    verdict=excluded.verdict,
                    matched_key=excluded.matched_key,
                    created_at=excluded.created_at,
                    consumed_at=NULL""",
                (entry_id, (draft or "").strip()[:4000], res["verdict"], res["matched_key"], now),
            )
        matched_key = res["matched_key"]
        misconception_text = ""
        misc_meta: dict[str, str] | None = None
        if res["verdict"] == "distractor" and matched_key and isinstance(options, dict):
            misconception_text = str(options.get(matched_key) or "")
            first_correct = next(
                (str(options.get(ck) or "") for ck in sorted(correct_keys) if options.get(ck)),
                expected_raw,
            )
            lookup_kwargs: dict[str, Any] = {
                "question": str(row["question"] or ""),
                "correct_text": first_correct,
                "wrong_text": misconception_text,
                "explanation": str(row["explanation"] or ""),
                "options": options if isinstance(options, dict) else None,
                "question_type": str(row["question_type"] or ""),
                "material_title": str(row["material_title"] or ""),
                "section_title": str(row["section_title"] or ""),
            }
            try:
                sig_params = inspect.signature(lookup_distractor_misconception).parameters
                has_varkw = any(
                    p.kind == inspect.Parameter.VAR_KEYWORD for p in sig_params.values()
                )
                if has_varkw or "subject_id" in sig_params:
                    lookup_kwargs["subject_id"] = str(row["subject_id"] or "")
                if has_varkw or "knowledge_point_id" in sig_params:
                    lookup_kwargs["knowledge_point_id"] = str(row["knowledge_point_id"] or "")
            except (TypeError, ValueError):
                pass
            # This lookup can initialize its tables on another connection.
            misc_meta = lookup_distractor_misconception(
                Path(self.db_path),
                "entry",
                entry_id,
                matched_key,
                **lookup_kwargs,
            )
        return {
            "entry_id": entry_id,
            "verdict": res["verdict"],
            "matched_key": matched_key,
            "misconception_option_text": misconception_text,
            "misconception_code": (misc_meta or {}).get("code", ""),
            "misconception_tag": (misc_meta or {}).get("tag", ""),
            "misconception_reason": (misc_meta or {}).get("reason", ""),
            "misconception_bridge": (misc_meta or {}).get("bridge", ""),
        }

    def confirmation_context(
        self,
        entry_id: int,
        entry: dict | None = None,
        now: float | None = None,
        *,
        for_grading: bool = False,
    ) -> dict:
        """Compute pending-confirmation status, re-phrased stem, and adaptive recall-first flag."""
        now = time.time() if now is None else now
        rephrased: str | None = None
        with self.connect() as conn:
            initialize_practice(conn)
            prior = _latest_pending_pass(conn, entry_id)
            source_token = prior["outcome"].get("grade_token") if prior is not None else None
            bound_digest = prior["outcome"].get("question_digest") if prior is not None else None
            if source_token and entry is not None:
                token_row = conn.execute(
                    "SELECT * FROM practice_grade_tokens WHERE entry_id=? AND grade_token=?",
                    (entry_id, source_token),
                ).fetchone()
                bound_digest = dict(token_row).get("question_digest") if token_row else None
            if entry is not None and (bound_digest or source_token) and bound_digest != grade_question_digest(entry):
                prior = None
            ready_strict = prior is not None and now - prior["reviewed_at"] >= DAY
            if ready_strict:
                # Discard grading previews that were never saved as a review.
                prompt_row = conn.execute(
                    """SELECT question FROM practice_confirmation_prompts
                    WHERE entry_id=? AND source_request_id=?""",
                    (entry_id, source_token or prior["request_id"]),
                ).fetchone()
                if prompt_row and str(prompt_row["question"] or "").strip():
                    rephrased = str(prompt_row["question"]).strip()

        if for_grading:
            return {
                "confirmation_source_request_id": prior["request_id"] if ready_strict else "",
                "rephrased_question": rephrased,
            }

        pending = prior is not None
        kc_p_mastery: float | None = None
        if entry is not None:
            kc_id = (
                str(entry.get("knowledge_point_id") or "").strip()
                or str(entry.get("section_title") or "").strip()
            )
            if kc_id:
                try:
                    from .learner_model import get_single_kc_p_mastery

                    with self.connect() as conn:
                        kc_p_mastery = get_single_kc_p_mastery(conn, kc_id, now=now)
                except Exception:
                    kc_p_mastery = None

        adaptive_recall_first = bool(
            pending or kc_p_mastery is None or kc_p_mastery < 0.6
        )
        return {
            "pending_confirmation": pending,
            "ready_for_strict_recheck": ready_strict,
            "rephrased_question": rephrased,
            "kc_p_mastery": kc_p_mastery,
            "adaptive_recall_first": adaptive_recall_first,
        }

    # ---- T6: graded hints -------------------------------------------------
    #
    # Level 1 (a direction) and 2 (the next step) are cached per question; level
    # 3 (the full solution) is only ever produced through the explicit reveal
    # endpoint. The usage log keeps every request, and the state row is what an
    # answer record copies when the learner rates the question — then it is
    # cleared, so "this attempt" never inherits the last one's help.
    def hint(
        self,
        entry_id: int,
        level: int,
        *,
        prompt_version: str | None = None,
    ) -> dict | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM practice_hint WHERE entry_id=? AND level=?", (entry_id, level)
            ).fetchone()
        if not row:
            return None
        if prompt_version is not None and str(row["prompt_version"] or "") != prompt_version:
            return None
        return dict(row)

    def save_hint(
        self,
        entry_id: int,
        level: int,
        content: str,
        model: str,
        prompt_version: str,
        now: float | None = None,
    ) -> dict:
        now = time.time() if now is None else now
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO practice_hint(entry_id, level, content, created_at, model, prompt_version)
                VALUES(?, ?, ?, ?, ?, ?)
                ON CONFLICT(entry_id, level) DO UPDATE SET
                    content=excluded.content,
                    created_at=excluded.created_at,
                    model=excluded.model,
                    prompt_version=excluded.prompt_version
                WHERE practice_hint.prompt_version != excluded.prompt_version""",
                (entry_id, level, content, now, model, prompt_version),
            )
            row = conn.execute(
                "SELECT * FROM practice_hint WHERE entry_id=? AND level=?", (entry_id, level)
            ).fetchone()
        return dict(row)

    def record_hint(
        self,
        entry_id: int,
        level: int,
        *,
        revealed: bool = False,
        now: float | None = None,
    ) -> dict:
        now = time.time() if now is None else now
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO practice_hint_usage(entry_id, level, revealed, requested_at) VALUES(?, ?, ?, ?)",
                (entry_id, level, int(revealed), now),
            )
            conn.execute(
                """INSERT INTO practice_hint_state(entry_id, hint_level_used, hint_used_at,
                    answer_revealed, answer_revealed_at)
                VALUES(?, ?, ?, ?, ?)
                ON CONFLICT(entry_id) DO UPDATE SET
                    hint_level_used=MAX(practice_hint_state.hint_level_used, excluded.hint_level_used),
                    hint_used_at=COALESCE(practice_hint_state.hint_used_at, excluded.hint_used_at),
                    answer_revealed=MAX(practice_hint_state.answer_revealed, excluded.answer_revealed),
                    answer_revealed_at=CASE WHEN excluded.answer_revealed=1
                        THEN excluded.answer_revealed_at
                        ELSE practice_hint_state.answer_revealed_at END""",
                (entry_id, level, now, int(revealed), now if revealed else None),
            )
            row = conn.execute(
                "SELECT * FROM practice_hint_state WHERE entry_id=?", (entry_id,)
            ).fetchone()
        return dict(row)

    def hint_usage(self, entry_id: int) -> dict:
        with self.connect() as conn:
            state = conn.execute(
                "SELECT * FROM practice_hint_state WHERE entry_id=?", (entry_id,)
            ).fetchone()
            requests = conn.execute(
                "SELECT COUNT(*) FROM practice_hint_usage WHERE entry_id=?", (entry_id,)
            ).fetchone()[0]
        return {
            "hint_level_used": int(state["hint_level_used"]) if state else 0,
            "hint_used_at": state["hint_used_at"] if state else None,
            "answer_revealed": bool(state["answer_revealed"]) if state else False,
            "answer_revealed_at": state["answer_revealed_at"] if state else None,
            "requests": int(requests),
        }

    def hint_snapshot(self, entry_id: int) -> dict:
        with self.connect() as conn:
            conn.execute("BEGIN")
            state = conn.execute(
                "SELECT * FROM practice_hint_state WHERE entry_id=?", (entry_id,)
            ).fetchone()
            level = int(state["hint_level_used"]) if state else 0
            revealed = bool(state["answer_revealed"]) if state else False
            rows = conn.execute(
                "SELECT level, content FROM practice_hint WHERE entry_id=? AND level<=? ORDER BY level",
                (entry_id, min(level, 3 if revealed else 2)),
            ).fetchall()
            requests = conn.execute(
                "SELECT COUNT(*) FROM practice_hint_usage WHERE entry_id=?", (entry_id,)
            ).fetchone()[0]
        return {
            "hint_level_used": level,
            "hint_used_at": state["hint_used_at"] if state else None,
            "answer_revealed": revealed,
            "answer_revealed_at": state["answer_revealed_at"] if state else None,
            "requests": int(requests),
            "hints": {str(row["level"]): row["content"] for row in rows},
        }

    # ---- T7: evidence states ------------------------------------------------
    #
    # The state is derived from what the answer record already holds; nothing
    # here guesses. Priority: revealed beats hints beats an independent answer.
    # A manual mark is stored beside that derivation and never replaces it.
    _EXPLANATION_TYPES = {"short_answer", "qualitative", "essay", "free_response", "proof"}

    @staticmethod
    def _derive_state(event: dict | None, question_type: str) -> str:
        if not event:
            return "unattempted"
        outcome = event.get("outcome") or {}
        # Round 65 P0.1 + X2 Trust Firewall: self-report / L1 flashcard events
        # are NEVER counted as independent mastery evidence.
        if is_self_report_outcome(outcome):
            return "self_marked"
        correct = outcome.get("correct")
        if event.get("answer_revealed"):
            return "revealed"
        if event.get("hint_level_used", 0) > 0 and correct:
            return "hinted"
        # Round 66 P0.1: an LLM-only pass waits for a delayed, re-phrased, strict re-check.
        if correct is True and outcome.get("pending_confirmation"):
            return "pending"
        if correct is True and not event.get("answer_revealed"):
            return "independent"
        return "unmastered"

    @staticmethod
    def _pick_effective_latest_event(ordered_rows) -> dict | None:
        """Pick the latest non-undone, non-cram event ordered by `reviewed_at DESC, rowid DESC`,
        ignoring L1/self-report flashcard events whose `reviewed_at <= max_high_trust_ts`."""
        parsed: list[dict] = []
        max_ht_ts: float | None = None
        for row in ordered_rows:
            event = dict(row)
            raw_out = event.pop("outcome_json", None) if "outcome_json" in event else None
            try:
                outcome = json.loads(raw_out or "{}")
                if not isinstance(outcome, dict):
                    outcome = {}
            except (TypeError, ValueError):
                outcome = {}
            event["outcome"] = outcome
            if is_high_trust_outcome(outcome):
                ts = float(event.get("reviewed_at") or 0.0)
                if max_ht_ts is None or ts > max_ht_ts:
                    max_ht_ts = ts
            parsed.append(event)
        for event in parsed:
            if (
                max_ht_ts is not None
                and is_self_report_outcome(event["outcome"])
                and float(event.get("reviewed_at") or 0.0) <= max_ht_ts
            ):
                continue
            return event
        return parsed[0] if parsed else None

    def _latest_event(self, conn: sqlite3.Connection, entry_id: int) -> dict | None:
        # A withdrawn verdict is history, not evidence of current mastery.
        # Chronological order (reviewed_at DESC, rowid DESC) + high-trust firewall.
        rows = conn.execute(
            """SELECT * FROM practice_review_events WHERE entry_id=?
            AND undone_at IS NULL AND COALESCE(is_cram, 0) = 0
            ORDER BY reviewed_at DESC, rowid DESC""",
            (entry_id,),
        ).fetchall()
        if not rows:
            return None
        return self._pick_effective_latest_event(rows)

    def _evidence_payload(
        self,
        entry_id: int,
        question_type: str,
        event,
        mark,
        attempts: int,
    ) -> dict:
        state = self._derive_state(event, question_type)
        explanation = state == "independent" and (
            question_type in self._EXPLANATION_TYPES
            or (event or {}).get("outcome", {}).get("correct") is None
        )
        return {
            "entry_id": entry_id,
            "state": state,
            "explanation_question": explanation,
            "question_type": question_type,
            "attempts": int(attempts),
            "hint_level_used": int(event["hint_level_used"]) if event else 0,
            "answer_revealed": bool(event["answer_revealed"]) if event else False,
            "correct": ((event or {}).get("outcome") or {}).get("correct"),
            "rating": ((event or {}).get("outcome") or {}).get("rating"),
            "reviewed_at": event["reviewed_at"] if event else None,
            "self_marked_mastered": bool(mark["self_marked_mastered"]) if mark else False,
            "marked_at": mark["marked_at"] if mark else None,
        }

    def evidence(self, entry_id: int) -> dict:
        with self.connect() as conn:
            entry = conn.execute(
                "SELECT question_type FROM notebook_entries WHERE id=?", (entry_id,)
            ).fetchone()
            event = self._latest_event(conn, entry_id)
            mark = conn.execute(
                "SELECT * FROM practice_mastery_mark WHERE entry_id=?", (entry_id,)
            ).fetchone()
            attempts = conn.execute(
                "SELECT COUNT(*) FROM practice_review_events WHERE entry_id=?", (entry_id,)
            ).fetchone()[0]
        question_type = (entry["question_type"] if entry else "") or ""
        return self._evidence_payload(entry_id, question_type, event, mark, int(attempts))

    def mark_mastery(self, entry_id: int, mastered: bool, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO practice_mastery_mark(entry_id, self_marked_mastered, marked_at)
                VALUES(?, ?, ?)
                ON CONFLICT(entry_id) DO UPDATE SET
                    self_marked_mastered=excluded.self_marked_mastered,
                    marked_at=CASE WHEN excluded.self_marked_mastered=1
                        THEN excluded.marked_at ELSE NULL END""",
                (entry_id, int(mastered), now if mastered else None),
            )
        return self.evidence(entry_id)

    # Grouping labels for the "spread the evidence out" views. A question can
    # belong to a chapter (section) and to a knowledge point (topic); both are
    # already columns on the entry, so grouping needs no new model.
    GROUP_COLUMNS = {"chapter": "section_title", "topic": "knowledge_point_id"}

    def evidence_batch(
        self,
        entry_ids: list[int],
        limit: int = 200,
        *,
        allowed_material_ids: set[str] | None = None,
    ) -> dict:
        """Evidence for the rows a list is about to show.

        One query per fact table (entries, latest events, marks, attempt counts)
        rather than one round trip per row: a 200-row page used to open 800
        connections, which was the difference between ~40ms and >200ms.
        """
        seen = list(dict.fromkeys(int(value) for value in entry_ids))
        requested = len(seen)
        selected = seen[:limit]
        if not selected:
            return {"items": [], "truncated": False}
        placeholders = ",".join("?" * len(selected))
        from deeptutor.multi_user.learning_access import notebook_entry_acl_sql

        assigned = assigned_reading_material_ids()
        if assigned is not None:
            allowed_material_ids = (
                assigned
                if allowed_material_ids is None
                else assigned.intersection(allowed_material_ids)
            )
        acl_sql, acl_params = notebook_entry_acl_sql(allowed_material_ids, alias="")
        with self.connect() as conn:
            entries = {
                int(row["id"]): (row["question_type"] or "")
                for row in conn.execute(
                    f"SELECT id, question_type FROM notebook_entries WHERE id IN ({placeholders}){acl_sql}",  # nosec B608
                    [*selected, *acl_params],
                )
            }
            selected = [entry_id for entry_id in selected if entry_id in entries]
            if not selected:
                return {"items": [], "truncated": requested > limit}
            placeholders = ",".join("?" * len(selected))
            latest: dict[int, dict] = {}
            by_entry: dict[int, list] = {}
            for row in conn.execute(
                f"""SELECT e.*
                    FROM practice_review_events e
                    WHERE e.entry_id IN ({placeholders})
                      AND e.undone_at IS NULL
                      AND COALESCE(e.is_cram, 0) = 0
                    ORDER BY e.entry_id ASC, e.reviewed_at DESC, e.rowid DESC""",
                selected,
            ):
                by_entry.setdefault(int(row["entry_id"]), []).append(row)
            for eid_k, erows in by_entry.items():
                picked = self._pick_effective_latest_event(erows)
                if picked is not None:
                    latest[eid_k] = picked
            marks = {
                int(row["entry_id"]): row
                for row in conn.execute(
                    f"SELECT * FROM practice_mastery_mark WHERE entry_id IN ({placeholders})",
                    selected,
                )
            }
            counts = {
                int(row["entry_id"]): int(row["n"])
                for row in conn.execute(
                    f"""SELECT entry_id, COUNT(*) AS n FROM practice_review_events
                        WHERE entry_id IN ({placeholders})
                        GROUP BY entry_id""",
                    selected,
                )
            }
        items = [
            self._evidence_payload(
                entry_id,
                entries[entry_id],
                latest.get(entry_id),
                marks.get(entry_id),
                counts.get(entry_id, 0),
            )
            for entry_id in selected
            if entry_id in entries
        ]
        return {"items": items, "truncated": requested > limit}

    def evidence_summary(
        self,
        session_ids: list[str] | None = None,
        *,
        allowed_material_ids: set[str] | None = None,
        scope_filter: Any | None = None,
    ) -> dict:
        with self.connect() as conn:
            scope, params = self._scope(
                session_ids,
                allowed_material_ids,
                conn=conn,
                scope_filter=scope_filter,
            )
            entry_rows = conn.execute(
                f"""SELECT n.id, n.question_type
                    FROM notebook_entries n
                    LEFT JOIN sessions s ON s.id = n.session_id
                    WHERE {scope}""",  # nosec B608 - fixed scope SQL
                params,
            ).fetchall()
            ev_by_entry: dict[int, list] = {}
            if entry_rows:
                eids = [int(r["id"]) for r in entry_rows]
                ev_rows = conn.execute(
                    """SELECT e.entry_id, e.reviewed_at, e.outcome_json, e.hint_level_used, e.answer_revealed
                       FROM practice_review_events e
                       WHERE e.undone_at IS NULL
                         AND COALESCE(e.is_cram, 0) = 0
                         AND e.entry_id IN (SELECT value FROM json_each(?))
                       ORDER BY e.entry_id ASC, e.reviewed_at DESC, e.rowid DESC""",
                    (json.dumps(eids),),
                ).fetchall()
                for er in ev_rows:
                    ev_by_entry.setdefault(int(er["entry_id"]), []).append(er)
            states = {"independent": 0, "pending": 0, "hinted": 0, "revealed": 0, "unmastered": 0}
            for row in entry_rows:
                event = self._pick_effective_latest_event(ev_by_entry.get(int(row["id"]), ()))
                if event is None:
                    continue
                state = self._derive_state(event, (row["question_type"] or ""))
                if state in states:
                    states[state] += 1
        total = sum(states.values())
        rates = {
            key: (round(value / total, 4) if total else 0.0) for key, value in states.items()
        }
        return {
            "total": total,
            "counts": states,
            "rates": rates,
            # "Reviewed answer" is the denominator: a question with no graded
            # attempt has no evidence either way.
            "denominator": total,
        }

    def _group_label(self, group_by: str, row) -> tuple[str, str]:
        if group_by == "chapter":
            book = (row["material_title"] or "").strip()
            section = (row["section_title"] or "").strip()
            if section:
                # The book is part of the identity: 「极限」 in two books is two
                # chapters, never one merged group.
                label = f"《{book}》§{section}" if book else f"§{section}"
                return f"{book}\u0000{section}", label
            if book:
                return f"{book}\u0000", f"《{book}》"
            return "\u0000", "未分章"
        topic = (row["knowledge_point_id"] or "").strip()
        return (topic or "\u0000"), (topic or "未标知识点")

    def evidence_grouped(
        self,
        session_ids: list[str] | None = None,
        group_by: str = "chapter",
        *,
        allowed_material_ids: set[str] | None = None,
        scope_filter: Any | None = None,
    ) -> dict:
        if group_by not in self.GROUP_COLUMNS:
            raise ValueError("group_by must be chapter or topic")
        with self.connect() as conn:
            scope, params = self._scope(
                session_ids,
                allowed_material_ids,
                conn=conn,
                scope_filter=scope_filter,
            )
            rows = conn.execute(
                f"""SELECT n.id, n.question_type, n.section_title, n.material_title,
                           n.knowledge_point_id
                    FROM notebook_entries n
                    LEFT JOIN sessions s ON s.id = n.session_id
                    WHERE {scope}""",  # nosec B608 - fixed scope SQL
                params,
            ).fetchall()
            ev_by_entry_grp: dict[int, list] = {}
            if rows:
                eids_grp = [int(r["id"]) for r in rows]
                for er in conn.execute(
                    """SELECT e.entry_id, e.reviewed_at, e.outcome_json, e.hint_level_used, e.answer_revealed
                       FROM practice_review_events e
                       WHERE e.undone_at IS NULL
                         AND COALESCE(e.is_cram, 0) = 0
                         AND e.entry_id IN (SELECT value FROM json_each(?))
                       ORDER BY e.entry_id ASC, e.reviewed_at DESC, e.rowid DESC""",
                    (json.dumps(eids_grp),),
                ):
                    ev_by_entry_grp.setdefault(int(er["entry_id"]), []).append(er)
            states = {"independent": 0, "pending": 0, "hinted": 0, "revealed": 0, "unmastered": 0}
            groups: dict[str, dict] = {}
            for row in rows:
                key, label = self._group_label(group_by, row)
                group = groups.setdefault(
                    key,
                    {"key": key, "label": label, "total": 0, "counts": {k: 0 for k in states}},
                )
                event = self._pick_effective_latest_event(ev_by_entry_grp.get(int(row["id"]), ()))
                state = self._derive_state(event, (row["question_type"] or ""))
                if state not in states:
                    continue
                states[state] += 1
                group["total"] += 1
                group["counts"][state] += 1
        total = sum(states.values())
        rates = {key: (round(value / total, 4) if total else 0.0) for key, value in states.items()}
        grouped = []
        ordered = sorted(
            enumerate(groups.values()),
            key=lambda pair: _natural_key(pair[1]["label"], pair[0]),
        )
        for _, group in ordered:
            denominator = group["total"]
            grouped.append(
                {
                    **group,
                    "denominator": denominator,
                    "rates": {
                        key: (round(value / denominator, 4) if denominator else 0.0)
                        for key, value in group["counts"].items()
                    },
                }
            )
        return {
            "group_by": group_by,
            "total": total,
            "counts": states,
            "rates": rates,
            "denominator": total,
            "groups": grouped,
        }

    def momentum_state(self, *, owner_id: str = "local", workspace_id: str = "") -> dict:
        from .feedback_engine import get_momentum_state, initialize_feedback_tables

        with self.connect() as conn:
            initialize_feedback_tables(conn)
            conn.execute("BEGIN")
            return get_momentum_state(conn, owner_id=owner_id, workspace_id=workspace_id)

    def round_recap(
        self,
        ids: list[int],
        *,
        session_run_id: str = "",
        allowed_material_ids: set[str] | None = None,
    ) -> list[dict]:
        """Return a post-round schedule and attempt details for each visible question, in round order."""
        ids = list(dict.fromkeys(ids))
        if not ids:
            return []
        placeholders = ",".join("?" for _ in ids)
        clean_run = str(session_run_id or "").strip()[:80]
        with self.connect() as conn:
            scope, scope_params = self._scope(None, allowed_material_ids, conn=conn)
            conn.execute("BEGIN")
            nb_cols = {
                str(r[1])
                for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
            }
            tax_cols_sql = (
                "COALESCE(n.grade_band, '') AS grade_band, "
                "COALESCE(n.subject_id, '') AS subject_id, "
                "COALESCE(n.module_id, '') AS module_id,"
                if {"grade_band", "subject_id", "module_id"}.issubset(nb_cols)
                else "'' AS grade_band, '' AS subject_id, '' AS module_id,"
            )
            run_filter = "AND e.session_run_id = ?" if clean_run else ""
            run_params = [clean_run] if clean_run else []
            rows = conn.execute(
                f"""WITH ranked_ev AS (
                        SELECT e.*,
                               ROW_NUMBER() OVER (
                                   PARTITION BY e.entry_id
                                   ORDER BY e.reviewed_at DESC, e.rowid DESC
                               ) AS rn
                        FROM practice_review_events e
                        WHERE e.entry_id IN ({placeholders})
                          AND e.undone_at IS NULL
                          {run_filter}
                    )
                    SELECT n.id, n.question, n.question_type, n.section_title, n.material_title,
                           n.knowledge_point_id, {tax_cols_sql}
                           COALESCE(r.due_at, n.updated_at) AS due_at,
                           COALESCE(r.interval_days, 1) AS interval_days,
                           COALESCE(r.is_mistake, 0) AS is_mistake,
                           COALESCE(r.streak, 0) AS streak,
                           COALESCE(r.review_count, 0) AS review_count,
                           ev.request_id AS last_request_id,
                           ev.rating AS last_rating,
                           ev.reviewed_at AS last_reviewed_at,
                           ev.outcome_json AS last_outcome_json,
                           COALESCE(ev.is_cram, 0) AS last_is_cram,
                           COALESCE(ev.session_run_id, '') AS last_session_run_id,
                           COALESCE(ev.misconception_code, '') AS last_misconception_code,
                           COALESCE(ev.artifact_id, '') AS last_artifact_id,
                           COALESCE(aa.grading_mode, '') AS grading_mode,
                           aa.score_earned,
                           aa.score_max,
                           COALESCE(aa.bug_tag, '') AS bug_tag,
                           COALESCE(aa.feedback_summary, '') AS feedback_summary,
                           COALESCE(aa.misconception_code, '') AS artifact_misconception_code,
                           COALESCE(aa.scratchpad_images_json, '[]') AS scratchpad_images_json
                    FROM notebook_entries n
                    LEFT JOIN sessions s ON s.id = n.session_id
                    LEFT JOIN practice_review_state r ON r.entry_id = n.id
                    LEFT JOIN ranked_ev ev ON ev.entry_id = n.id AND ev.rn = 1
                    LEFT JOIN practice_attempt_artifacts aa ON aa.artifact_id = ev.artifact_id AND ev.artifact_id != ''
                    WHERE n.id IN ({placeholders})
                      AND {scope}""",  # nosec B608
                (*[int(i) for i in ids], *run_params, *[int(i) for i in ids], *scope_params),
            ).fetchall()
            by_id: dict[int, dict[str, Any]] = {}
            for row in rows:
                item = dict(row)
                raw_out = item.pop("last_outcome_json", None)
                try:
                    out_obj = json.loads(raw_out) if raw_out else {}
                except (TypeError, ValueError):
                    out_obj = {}
                raw_imgs = item.pop("scratchpad_images_json", "[]")
                try:
                    imgs_list = json.loads(raw_imgs or "[]")
                except (TypeError, ValueError):
                    imgs_list = []
                art_mc = item.pop("artifact_misconception_code", "")
                if not item.get("last_misconception_code") and art_mc:
                    item["last_misconception_code"] = art_mc
                item["last_correct"] = out_obj.get("correct") if out_obj else None
                item["scratchpad_image_urls"] = [
                    str(im["url"]) for im in imgs_list if isinstance(im, dict) and im.get("url")
                ]
                by_id[int(item["id"])] = item
            return [by_id[int(i)] for i in ids if int(i) in by_id]

    def review(
        self,
        entry_id: int,
        request_id: str,
        version: int,
        rating: Rating,
        answer: str,
        now: float | None = None,
        *,
        self_report: bool = False,
        grade_token: str = "",
        confidence: ConfidenceLevel | None = None,
        timezone: str = "UTC",
        owner_id: str = "local",
        workspace_id: str = "",
        partner_id: str = "",
        language: str = "zh",
        response_time_ms: int | None = None,
        manual_rating: bool = False,
        session_run_id: str = "",
        cram_only: bool = False,
        misconception_code: str = "",
    ) -> dict:
        now = time.time() if now is None else validate_review_time(now)
        clean_token = (grade_token or "").strip()
        clean_session_run_id = str(session_run_id or "").strip()[:80]
        clean_mc_arg = str(misconception_code or "").strip()[:64]
        clean_conf: ConfidenceLevel | None = (
            confidence if confidence in CONFIDENCE_PROB else None
        )
        clean_rt_ms: int | None = (
            max(0, min(600_000, int(response_time_ms)))
            if response_time_ms is not None
            else None
        )
        study_target = load_study_target(timezone=timezone, now=now)
        entry_snapshot: dict | None = None
        cbm_quadrant: str | None = None
        fire_credited_labels: list[str] = []
        if not cram_only:
            from deeptutor.services.cognition.objectives import prepare_prerequisite_graph

            prepare_prerequisite_graph(
                self.db_path, entry_id, user_id=owner_id, workspace_id=workspace_id
            )
        with self.connect() as pre_conn:
            _ensure_review_event_hint_columns(pre_conn)
            _ensure_grade_token_columns(pre_conn)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            from deeptutor.services.cognition.practice import assert_entry_accessible

            entry = assert_entry_accessible(conn, entry_id)
            entry_snapshot = entry
            previous = conn.execute(
                "SELECT * FROM practice_review_events WHERE request_id=?", (request_id,)
            ).fetchone()
            if previous:
                prev_outcome = json.loads(previous["outcome_json"])
                same_token = (prev_outcome.get("grade_token") or "") == clean_token
                same_answer = previous["answer"] == answer or (
                    same_token and bool(clean_token) and (
                        previous["answer"].strip() == answer.strip()
                        or (prev_outcome.get("grade_image_only") is True and not answer.strip())
                    )
                )
                prev_cram = bool(
                    previous["is_cram"]
                    if "is_cram" in previous.keys()
                    else prev_outcome.get("cram_only")
                )
                prev_run = str(
                    previous["session_run_id"]
                    if "session_run_id" in previous.keys()
                    else prev_outcome.get("session_run_id") or ""
                )
                if (
                    previous["entry_id"] != entry_id
                    or prev_outcome.get("requested_rating", previous["rating"]) != rating
                    or not same_token
                    or not same_answer
                    or bool(prev_outcome.get("self_report")) != self_report
                    or prev_cram != bool(cram_only)
                    or prev_run != clean_session_run_id
                ):
                    raise ReviewConflict(
                        "This submission ID was already used for a different answer"
                    )
                if previous["undone_at"] is not None:
                    raise ReviewConflict(
                        "This review was undone. Reload the question before submitting a new answer."
                    )
                return prev_outcome
            row = conn.execute(
                "SELECT * FROM practice_review_state WHERE entry_id=?", (entry_id,)
            ).fetchone()
            state = dict(row) if row else {"version": 0}
            if state["version"] != version:
                raise ReviewConflict(
                    "This question changed in another tab. Reload it before reviewing again."
                )
            # T15: keep the exact state this attempt replaces. Undo restores it
            # verbatim instead of trying to invert the scheduler, which would
            # silently drift (streak/ease are not invertible).
            prev_state_json = json.dumps(state, sort_keys=True) if row else None
            resolved_row = conn.execute(
                "SELECT resolved FROM notebook_entries WHERE id=?", (entry_id,)
            ).fetchone()
            resolved_before = int(resolved_row["resolved"] or 0) if resolved_row else None

            # Round 63 P0: server-signed grade_token bridges SymPy/Rubric/Handwritten
            # grading into authoritative PracticeEvidence & PracticeAnalytics.
            tok_meta: dict | None = None
            if clean_token:
                tok_row = conn.execute(
                    "SELECT * FROM practice_grade_tokens WHERE grade_token=? AND entry_id=?",
                    (clean_token, entry_id),
                ).fetchone()
                token = dict(tok_row) if tok_row is not None else {}
                if (
                    not token
                    or token["consumed_at"] is not None
                    or not 0 <= now - float(token["created_at"]) <= 7200
                    or token.get("question_digest") != grade_question_digest(entry_snapshot)
                ):
                    raise ReviewConflict("This grade is no longer current. Grade the answer again before saving.")

                transcribed = str(token["transcribed_text"] or "").strip()
                grading_mode = str(token["grading_mode"] or "")
                image_only = (
                    grading_mode in {"multimodal_rubric", "multimodal_rubric_strict"}
                    and token.get("answer_digest") == grade_answer_digest("")
                )
                if token.get("answer_digest") != grade_answer_digest(answer) and not (
                    image_only and answer.strip() == transcribed
                ):
                    raise ReviewConflict("The answer changed after grading. Grade it again before saving.")
                if grading_mode in {"ai_rubric_strict", "multimodal_rubric_strict"}:
                    prior = _latest_pending_pass(conn, entry_id)
                    if (
                        prior is None
                        or now - prior["reviewed_at"] < DAY
                        or prior["request_id"] != token.get("confirmation_source_request_id")
                    ):
                        raise ReviewConflict(
                            "The confirmation attempt changed. Reload the question and grade the answer again."
                        )
                conn.execute(
                    "UPDATE practice_grade_tokens SET consumed_at=? WHERE grade_token=?",
                    (now, clean_token),
                )
                answer = transcribed if image_only else answer.strip()
                tok_meta = {
                    "passed": bool(token["passed"]),
                    "score_ratio": float(token["score_ratio"] or 0.0),
                    "grading_mode": grading_mode,
                    "grade_token": clean_token,
                    "grade_image_only": image_only,
                    "artifact_id": str(token.get("artifact_id") or "").strip(),
                    "misconception_code": str(token.get("misconception_code") or "").strip(),
                }

            # Objective answers are checked again at the transaction boundary.
            from .answers import check_answer

            if tok_meta is not None:
                correct: bool | None = bool(tok_meta["passed"])
            else:
                correct = None if self_report else check_answer(entry_snapshot, answer)
            if correct is False and rating != "again":
                raise ValueError("An incorrect answer must be reviewed again")

            token_artifact_id = (
                str(tok_meta.get("artifact_id") or "").strip()
                if tok_meta is not None
                else ""
            )
            token_mc = (
                str(tok_meta.get("misconception_code") or "").strip()
                if tok_meta is not None
                else ""
            )
            eff_mc_code = (
                (token_mc or clean_mc_arg)[:64]
                if (correct is False or rating == "again")
                else ""
            )

            # M8-Review §4.2: Cram-only drill isolation — never touch FSRS state,
            # FIRe implicit credit, closed_book gates, or cognitive BKT projections.
            if cram_only:
                if token_artifact_id:
                    from .attempt_artifacts import bind_artifact_to_request

                    bound_mc = bind_artifact_to_request(
                        conn,
                        artifact_id=token_artifact_id,
                        entry_id=entry_id,
                        request_id=request_id,
                    )
                    if bound_mc and (correct is False or rating == "again") and not eff_mc_code:
                        eff_mc_code = bound_mc[:64]
                hint_row = conn.execute(
                    "SELECT * FROM practice_hint_state WHERE entry_id=?", (entry_id,)
                ).fetchone()
                cram_hint_level = int(hint_row["hint_level_used"]) if hint_row else 0
                cram_hint_used_at = hint_row["hint_used_at"] if hint_row else None
                cram_revealed = int(hint_row["answer_revealed"]) if hint_row else 0
                cram_outcome: dict[str, Any] = {
                    "entry_id": entry_id,
                    "cram_only": True,
                    "is_cram": True,
                    **({"session_run_id": clean_session_run_id} if clean_session_run_id else {}),
                    **({"artifact_id": token_artifact_id} if token_artifact_id else {}),
                    **({"misconception_code": eff_mc_code} if eff_mc_code else {}),
                    "is_mistake": bool(state.get("is_mistake")),
                    "correct": correct,
                    "rating": rating,
                    "requested_rating": rating,
                    "self_report": self_report,
                    "familiar_skip": False,
                    "mastered": False,
                    "version": int(state.get("version") or 0),
                    "due_at": state.get("due_at"),
                    "interval_days": state.get("interval_days"),
                    "ease": state.get("ease"),
                    "streak": int(state.get("streak") or 0),
                    **(
                        {"response_time_ms": clean_rt_ms}
                        if clean_rt_ms is not None
                        else {}
                    ),
                    **(
                        {
                            "grade_token": tok_meta["grade_token"],
                            "grade_image_only": tok_meta["grade_image_only"],
                            "grading_mode": tok_meta["grading_mode"],
                            "rubric_score_ratio": tok_meta["score_ratio"],
                        }
                        if tok_meta is not None
                        else {}
                    ),
                }
                conn.execute(
                    """INSERT INTO practice_review_events(
                        request_id, entry_id, rating, answer, reviewed_at, outcome_json,
                        hint_level_used, hint_used_at, answer_revealed,
                        prev_state_json, resolved_before, response_time_ms, response_time_before,
                        mastery_undo_json, growth_undo_json,
                        artifact_id, session_run_id, is_cram, misconception_code,
                        reviewed_at_iso, scheduler_version
                    )
                    VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?, 'null', '{}', ?, ?, 1, ?, ?, ?)""",
                    (
                        request_id,
                        entry_id,
                        rating,
                        answer,
                        now,
                        _compact_outcome_json_for_storage(cram_outcome),
                        cram_hint_level,
                        cram_hint_used_at,
                        cram_revealed,
                        clean_rt_ms,
                        entry_snapshot.get("response_time"),
                        token_artifact_id,
                        clean_session_run_id,
                        eff_mc_code,
                        _utc_second_iso(now),
                        ACTIVE_SCHEDULER_VERSION,
                    ),
                )
                conn.execute("DELETE FROM practice_hint_state WHERE entry_id=?", (entry_id,))
                return cram_outcome

            # Round 66 P0.1: which grader decided, and whether an LLM-only pass is
            # still waiting for its delayed, re-phrased, strict confirmation.
            grading_tier = _grading_tier_for(tok_meta, correct, self_report)
            pending_confirmation = correct is True and grading_tier == "llm"
            confirmed_after_delay = correct is True and grading_tier == "llm_strict"

            # Round 66 P0.1: a recall-first draft graded before the options were shown.
            draft_row = conn.execute(
                """SELECT * FROM practice_recall_drafts
                WHERE entry_id=? AND consumed_at IS NULL AND created_at >= ?""",
                (entry_id, now - 7200),
            ).fetchone()
            recall_draft_verdict = str(draft_row["verdict"]) if draft_row else None
            if draft_row is not None:
                conn.execute(
                    "UPDATE practice_recall_drafts SET consumed_at=? WHERE entry_id=?",
                    (now, entry_id),
                )

            # A new local verdict supersedes the previous state even on a clock
            # rollback. Keep ties in commit order (rowid). Token expiry above,
            # imported timestamps and the self-report firewall use real time.
            if not self_report and state.get("last_review_at") is not None:
                now = max(now, float(state["last_review_at"]))

            # Round 65 P0.1: Familiar skip (`self_report=True`) is NOT a CBM calibration sample
            # and does NOT count as verified mastery.
            is_familiar_skip = bool(self_report and rating in {"good", "easy"})
            if self_report:
                clean_conf = None

            # Round 64 P1.1: Certainty-Based Marking (CBM) quadrant classification
            is_success_verdict = (
                correct is True
                or (correct is None and not self_report and rating in {"good", "easy"})
            )
            if clean_conf is not None:
                if clean_conf == "certain" and not is_success_verdict:
                    cbm_quadrant = "hypercorrection_trap"
                elif clean_conf == "guess" and is_success_verdict:
                    cbm_quadrant = "lucky_guess"
                elif is_success_verdict:
                    cbm_quadrant = "calibrated_hit"
                else:
                    cbm_quadrant = "calibrated_miss"

            # Round 65 P0.2: Capture pre-review FSRS predicted recall & local per-KC A/B arm
            from .fsrs_optimizer_local import get_active_fsrs_weights

            active_weights = get_active_fsrs_weights(self.db_path)
            predicted_r: float | None = None
            if not self_report and state.get("last_review_at") is not None:
                predicted_r = compute_card_retrievability(state, now, weights=active_weights)
            kc_for_ab = (
                str(entry_snapshot.get("knowledge_point_id") or "").strip()
                or str(entry_snapshot.get("section_title") or "").strip()
            )
            try:
                from .experiments import get_kc_assignments

                ab_assignments = get_kc_assignments(kc_for_ab)
            except Exception:
                ab_assignments = {}

            hint_row = conn.execute(
                "SELECT * FROM practice_hint_state WHERE entry_id=?", (entry_id,)
            ).fetchone()
            hint_level = int(hint_row["hint_level_used"]) if hint_row else 0
            hint_used_at = hint_row["hint_used_at"] if hint_row else None
            answer_revealed = int(hint_row["answer_revealed"]) if hint_row else 0

            target_pace_ms = compute_target_pace_ms(entry_snapshot)
            fluency_modulated = False
            fluency_state: str | None = None
            normal_good_state: dict | None = None
            effective_rating: Rating = rating

            # Round 69 P1 (Q6): Auto-grade response-time fluency modulation (`good -> hard`)
            # ONLY on objectively verified passes when latency exceeds `2.0x` adaptive pace.
            # Manual self-ratings (`manual_rating=True` or `correct is None`) 100% honor user choice.
            # R22-HIGH-03: Preserve tier-governed desired_retention (never escalate L1 0.85 -> 0.95)
            # while ALWAYS passing `days_to_exam` so pre-exam hard interval capping stays active!
            preserve_tier_retention = bool(
                study_target.get("triage_dr_lock")
                or study_target.get("tier_governed_retention")
                or study_target.get("overview_only_no_debt")
            )
            eff_days_to_exam = study_target["days_to_exam"]
            if (
                clean_rt_ms is not None
                and correct is True
                and not self_report
                and not manual_rating
                and not pending_confirmation
                and rating == "good"
                and hint_level == 0
                and not answer_revealed
                and cbm_quadrant != "lucky_guess"
            ):
                if clean_rt_ms > int(2.0 * target_pace_ms):
                    fluency_modulated = True
                    fluency_state = "slow_correct"
                    effective_rating = "hard"
                    normal_good_state = schedule(
                        state,
                        "good",
                        now,
                        desired_retention=float(study_target["desired_retention"]),
                        days_to_exam=eff_days_to_exam,
                        skip_exam_retention_escalation=preserve_tier_retention,
                        confidence=clean_conf,
                        self_report=False,
                        weights=active_weights,
                    )
                    if float(normal_good_state.get("interval_days") or 0.0) >= 4.0:
                        n_ivl, n_due = apply_fsrs_fuzz_load_balance(
                            conn,
                            entry_id=entry_id,
                            base_interval_days=float(normal_good_state["interval_days"]),
                            now=now,
                            days_to_exam=eff_days_to_exam,
                        )
                        normal_good_state["interval_days"] = n_ivl
                        normal_good_state["due_at"] = n_due
                else:
                    fluency_state = "fluent_correct"

            max_high_trust_ts: float | None = None
            if self_report and not cram_only:
                ht_rows = conn.execute(
                    """SELECT reviewed_at, outcome_json FROM practice_review_events
                    WHERE entry_id=? AND undone_at IS NULL AND COALESCE(is_cram, 0) = 0""",
                    (entry_id,),
                ).fetchall()
                for hrow in ht_rows:
                    try:
                        hout = json.loads(hrow["outcome_json"] or "{}")
                    except (TypeError, ValueError):
                        hout = {}
                    if is_high_trust_outcome(hout):
                        ts_h = float(hrow["reviewed_at"] or 0.0)
                        if max_high_trust_ts is None or ts_h > max_high_trust_ts:
                            max_high_trust_ts = ts_h
            superseded_by_high_trust = bool(
                self_report
                and not cram_only
                and max_high_trust_ts is not None
                and float(now) <= max_high_trust_ts
            )

            next_state = schedule(
                state,
                effective_rating,
                now,
                desired_retention=float(study_target["desired_retention"]),
                days_to_exam=eff_days_to_exam,
                skip_exam_retention_escalation=preserve_tier_retention,
                confidence=clean_conf,
                self_report=self_report,
                weights=active_weights,
            )
            if (
                not pending_confirmation
                and not self_report
                and float(next_state.get("interval_days") or 0.0) >= 4.0
            ):
                bal_ivl, bal_due = apply_fsrs_fuzz_load_balance(
                    conn,
                    entry_id=entry_id,
                    base_interval_days=float(next_state["interval_days"]),
                    now=now,
                    days_to_exam=eff_days_to_exam,
                )
                next_state["interval_days"] = bal_ivl
                next_state["due_at"] = bal_due
            if validate_review_time(next_state["due_at"]) <= now:
                raise ValueError("Review due_at must be later than now")
            _ensure_review_state_columns(conn)
            mistake = bool(state.get("is_mistake")) or effective_rating == "again"
            if superseded_by_high_trust:
                outcome = {
                    "entry_id": entry_id,
                    "is_mistake": bool(state.get("is_mistake")),
                    "correct": correct,
                    "rating": effective_rating,
                    "requested_rating": rating,
                    "self_report": True,
                    "trust_tier": "L1_flashcard",
                    "grading_tier": "self_report",
                    "familiar_skip": is_familiar_skip,
                    "mastered": False,
                    "archived_only": True,
                    "version": int(state.get("version") or 0),
                    "due_at": state.get("due_at"),
                    "interval_days": state.get("interval_days"),
                    "ease": state.get("ease"),
                    "streak": int(state.get("streak") or 0),
                    "lapses": int(state.get("lapses") or 0),
                    "review_count": int(state.get("review_count") or 0),
                    "last_review_at": state.get("last_review_at"),
                }
                conn.execute(
                    """INSERT INTO practice_review_events(request_id, entry_id, rating, answer,
                        reviewed_at, outcome_json, hint_level_used, hint_used_at, answer_revealed,
                        prev_state_json, resolved_before, response_time_ms, response_time_before,
                        mastery_undo_json, growth_undo_json,
                        artifact_id, session_run_id, is_cram, misconception_code,
                        reviewed_at_iso, scheduler_version)
                    VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?, 'null', '{}', ?, ?, 0, ?, ?, ?)""",
                    (
                        request_id,
                        entry_id,
                        effective_rating,
                        answer,
                        now,
                        _compact_outcome_json_for_storage(outcome),
                        hint_level,
                        hint_used_at,
                        answer_revealed,
                        clean_rt_ms,
                        entry_snapshot.get("response_time"),
                        token_artifact_id,
                        clean_session_run_id,
                        eff_mc_code,
                        _utc_second_iso(now),
                        ACTIVE_SCHEDULER_VERSION,
                    ),
                )
                conn.execute("DELETE FROM practice_hint_state WHERE entry_id=?", (entry_id,))
                return outcome

            conn.execute(
                """
                INSERT INTO practice_review_state(entry_id, is_mistake, first_wrong_at, due_at,
                    interval_days, ease, stability, difficulty, card_state,
                    streak, lapses, review_count, last_review_at, version,
                    effective_anchor_at, last_explicit_stability, consecutive_implicit_count)
                VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(entry_id) DO UPDATE SET is_mistake=excluded.is_mistake, due_at=excluded.due_at,
                    first_wrong_at=CASE WHEN practice_review_state.is_mistake=0 AND excluded.is_mistake=1
                        THEN excluded.first_wrong_at ELSE practice_review_state.first_wrong_at END,
                    interval_days=excluded.interval_days, ease=excluded.ease,
                    stability=excluded.stability, difficulty=excluded.difficulty, card_state=excluded.card_state,
                    streak=excluded.streak, lapses=excluded.lapses, review_count=excluded.review_count,
                    last_review_at=excluded.last_review_at, version=excluded.version,
                    effective_anchor_at=excluded.effective_anchor_at,
                    last_explicit_stability=excluded.last_explicit_stability,
                    consecutive_implicit_count=excluded.consecutive_implicit_count
            """,
                (
                    entry_id,
                    int(mistake),
                    now,
                    *(
                        next_state.get(key)
                        for key in (
                            "due_at",
                            "interval_days",
                            "ease",
                            "stability",
                            "difficulty",
                            "card_state",
                            "streak",
                            "lapses",
                            "review_count",
                            "last_review_at",
                            "version",
                            "effective_anchor_at",
                            "last_explicit_stability",
                            "consecutive_implicit_count",
                        )
                    ),
                ),
            )
            if effective_rating == "again":
                conn.execute("UPDATE notebook_entries SET resolved=0 WHERE id=?", (entry_id,))
            if clean_rt_ms is not None:
                conn.execute(
                    "UPDATE notebook_entries SET response_time=? WHERE id=?",
                    (round(clean_rt_ms / 1000.0, 2), entry_id),
                )

            # Round 64 P1.2 + Round 65 P0.1: FIRe (Fractional Implicit Repetition) downward credit
            # STRICTLY requires machine-verified correctness (`correct is True`, incl. signed grade_token),
            # never self_report, never hinted, never revealed, and never a lucky guess.
            if (
                correct is True
                and not self_report
                and not pending_confirmation
                and effective_rating in {"good", "easy"}
                and hint_level == 0
                and not answer_revealed
                and cbm_quadrant != "lucky_guess"
            ):
                conn.execute("SAVEPOINT implicit_credit")
                try:
                    from .closed_loop_engine import propagate_fire_implicit_credit

                    fire_credited_labels = propagate_fire_implicit_credit(
                        conn,
                        entry=entry_snapshot,
                        request_id=request_id,
                        now=now,
                    )
                except Exception:
                    # The optional credit cannot commit without its audit row.
                    conn.execute("ROLLBACK TO implicit_credit")
                finally:
                    conn.execute("RELEASE implicit_credit")

            outcome = {
                **next_state,
                "entry_id": entry_id,
                "is_mistake": mistake,
                "correct": correct,
                "rating": effective_rating,
                "requested_rating": rating,
                "self_report": self_report,
                "familiar_skip": is_familiar_skip,
                "mastered": (
                    effective_rating in {"good", "easy"}
                    and cbm_quadrant != "lucky_guess"
                    and not self_report
                    and not pending_confirmation
                ),
                **(
                    {
                        "response_time_ms": clean_rt_ms,
                        "target_pace_ms": target_pace_ms,
                    }
                    if clean_rt_ms is not None
                    else {}
                ),
                **({"fluency_state": fluency_state} if fluency_state else {}),
                **(
                    {
                        "fluency_modulated": True,
                        "normal_interval_days": normal_good_state["interval_days"],
                        "normal_due_at": normal_good_state["due_at"],
                        "normal_state": normal_good_state,
                    }
                    if (fluency_modulated and normal_good_state is not None)
                    else {}
                ),
                **({"grading_tier": grading_tier} if grading_tier else {}),
                **({"trust_tier": "L1_flashcard"} if self_report else {}),
                **({"pending_confirmation": True} if pending_confirmation else {}),
                **({"confirmed_after_delay": True} if confirmed_after_delay else {}),
                **(
                    {
                        "recall_draft_verdict": recall_draft_verdict,
                        "generative_recall": bool(recall_draft_verdict == "correct" and correct is True),
                    }
                    if recall_draft_verdict
                    else {}
                ),
                **(
                    {"confidence_status": "unrated"}
                    if (clean_conf is None and not self_report)
                    else {}
                ),
                **(
                    {"predicted_retrievability": round(predicted_r, 4)}
                    if predicted_r is not None
                    else {}
                ),
                **(
                    {"ab_assignments": ab_assignments}
                    if ab_assignments
                    else {}
                ),
                **(
                    {
                        "confidence": clean_conf,
                        "confidence_prob": CONFIDENCE_PROB[clean_conf],
                        "cbm_quadrant": cbm_quadrant,
                        "hypercorrection_alert": cbm_quadrant == "hypercorrection_trap",
                        "lucky_guess_intercepted": cbm_quadrant == "lucky_guess",
                    }
                    if clean_conf is not None
                    else {}
                ),
                **(
                    {
                        "fire_credited_count": len(fire_credited_labels),
                        "fire_credited_labels": fire_credited_labels,
                    }
                    if fire_credited_labels
                    else {}
                ),
                **(
                    {
                        "grade_token": tok_meta["grade_token"],
                        "grade_image_only": tok_meta["grade_image_only"],
                        "grading_mode": tok_meta["grading_mode"],
                        "rubric_score_ratio": tok_meta["score_ratio"],
                    }
                    if tok_meta is not None
                    else {}
                ),
            }
            from .feedback_engine import record_attempt_feedback

            was_mistake = bool(state.get("is_mistake"))
            reward_pulse = record_attempt_feedback(
                conn,
                owner_id=owner_id,
                workspace_id=workspace_id,
                entry_id=entry_id,
                request_id=request_id,
                rating=effective_rating,
                correct=correct,
                was_mistake=was_mistake,
                hint_level_used=hint_level,
                answer_revealed=bool(answer_revealed),
                answer=answer,
                partner_id=partner_id,
                language=language,
                now=now,
            )
            outcome["reward_pulse"] = reward_pulse
            if correct is True and (hint_level or answer_revealed):
                from .closed_book import register_in_transaction

                gate = register_in_transaction(
                    conn,
                    entry_id=entry_id,
                    kc_id=str(entry_snapshot.get("knowledge_point_id") or ""),
                    material_id=str(entry_snapshot.get("material_id") or ""),
                    question=str(entry_snapshot.get("question") or ""),
                    expected_answer=str(entry_snapshot.get("correct_answer") or ""),
                    hints_used=max(hint_level, int(bool(answer_revealed))),
                    solve_event_id=request_id,
                    now_ts=now,
                )
                outcome["closed_book_retest_id"] = gate["retest_id"]
                updated = conn.execute(
                    "SELECT version, stability, due_at FROM practice_review_state WHERE entry_id=?",
                    (entry_id,),
                ).fetchone()
                outcome.update(version=updated[0], stability=updated[1], due_at=updated[2])
                outcome["mastered"] = False

            from deeptutor.services.cognition.practice import record_review

            if token_artifact_id:
                from .attempt_artifacts import bind_artifact_to_request

                bound_mc = bind_artifact_to_request(
                    conn,
                    artifact_id=token_artifact_id,
                    entry_id=entry_id,
                    request_id=request_id,
                )
                if bound_mc and (correct is False or effective_rating == "again") and not eff_mc_code:
                    eff_mc_code = bound_mc[:64]

            if clean_session_run_id:
                outcome["session_run_id"] = clean_session_run_id
            if token_artifact_id:
                outcome["artifact_id"] = token_artifact_id
            if eff_mc_code:
                outcome["misconception_code"] = eff_mc_code

            cognitive_id = record_review(
                conn,
                user_id=owner_id,
                workspace_id=workspace_id,
                entry=entry_snapshot or dict(entry),
                request_id=request_id,
                rating=effective_rating,
                outcome=outcome,
                now=now,
                hint_level=hint_level,
                revealed=answer_revealed,
                misconception_code=eff_mc_code,
            )
            link = conn.execute(
                """SELECT l.path_id,l.objective_id,s.fsrs_consecutive_lapses FROM cognitive_evidence_log e
                JOIN learner_kc_state s ON e.kc_id=s.kc_id AND s.user_id=e.user_id AND s.workspace_id=e.workspace_id
                JOIN kc_objective_links l ON l.kc_id=s.kc_id AND l.user_id=e.user_id AND l.workspace_id=e.workspace_id
                WHERE e.event_id=? ORDER BY (l.path_id=e.path_id) DESC,l.is_primary DESC,l.path_id,l.objective_id LIMIT 1""",
                (cognitive_id,),
            ).fetchone()
            if link and (
                correct is False or (correct is True and not hint_level and not answer_revealed)
            ):
                lapses = link[2]
                outcome["mastery_sync"] = {
                    "path_id": link[0],
                    "kp_id": link[1],
                    "streak": lapses,
                    "revoked": lapses >= 2,
                    "tier": "mastery_revoked"
                    if lapses >= 2
                    else "decay_warning"
                    if lapses
                    else "cleared",
                }
            growth_undo: dict[str, Any] = {}
            conn.execute(
                """INSERT INTO practice_review_events(request_id, entry_id, rating, answer,
                    reviewed_at, outcome_json, hint_level_used, hint_used_at, answer_revealed,
                    prev_state_json, resolved_before, response_time_ms, response_time_before,
                    mastery_undo_json, growth_undo_json,
                    artifact_id, session_run_id, is_cram, misconception_code,
                    reviewed_at_iso, scheduler_version)
                VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'null', ?, ?, ?, 0, ?, ?, ?)""",
                (
                    request_id,
                    entry_id,
                    effective_rating,
                    answer,
                    now,
                    _compact_outcome_json_for_storage(outcome),
                    hint_level,
                    hint_used_at,
                    answer_revealed,
                    prev_state_json,
                    resolved_before,
                    clean_rt_ms,
                    entry_snapshot.get("response_time"),
                    json.dumps(growth_undo, ensure_ascii=False),
                    token_artifact_id,
                    clean_session_run_id,
                    eff_mc_code,
                    _utc_second_iso(now),
                    ACTIVE_SCHEDULER_VERSION,
                ),
            )
            # "This attempt" ends here; the usage log keeps the history.
            conn.execute("DELETE FROM practice_hint_state WHERE entry_id=?", (entry_id,))

        from deeptutor.services.cognition.outbox import drain_cognitive_outbox

        drain_cognitive_outbox(self.db_path, user_id=owner_id, workspace_id=workspace_id)

        try:
            from .fsrs_optimizer_local import maybe_schedule_idle_fsrs_refit

            maybe_schedule_idle_fsrs_refit(self.db_path)
        except Exception:  # noqa: BLE001
            logger.debug("Idle FSRS refit scheduling skipped", exc_info=True)

        if not cram_only and not pending_confirmation and not self_report:
            try:
                from deeptutor.multi_user.learning_access import assigned_reading_material_ids
                from .scheduler import disperse_siblings_in_db

                disperse_siblings_in_db(
                    self.db_path,
                    reviewed_entry_id=entry_id,
                    now=now,
                    days_to_exam=eff_days_to_exam,
                    weights=active_weights,
                    allowed_material_ids=assigned_reading_material_ids(),
                )
            except Exception:  # noqa: BLE001
                logger.debug("Silent sibling dispersion skipped", exc_info=True)

        try:
            from deeptutor.services.settings.beta_telemetry import record_beta_event

            record_beta_event(
                "first_review_completed",
                status_code="ok",
                meta={"surface": "practice", "cards_reviewed": 1},
            )
        except Exception:  # noqa: BLE001
            logger.debug("Review beta telemetry skipped", exc_info=True)
        return outcome

    def override_fluency_modulation(
        self,
        entry_id: int,
        request_id: str,
        now: float | None = None,
    ) -> dict:
        """Round 69 P1 (Q6): 1-click user override (`按正常间隔记录`) restoring the normal `good`
        FSRS schedule when an interrupted attempt triggered slow-response modulation."""
        now = time.time() if now is None else validate_review_time(now)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            ensure_review_sequence(conn)
            from deeptutor.services.cognition.practice import assert_entry_accessible

            entry = assert_entry_accessible(conn, entry_id)
            event = conn.execute(
                "SELECT * FROM practice_review_events WHERE request_id=?",
                (request_id,),
            ).fetchone()
            if not event or int(event["entry_id"]) != int(entry_id):
                raise LookupError("Review attempt not found for this question")
            if event["undone_at"] is not None:
                raise ReviewConflict("This review was already undone")

            latest = conn.execute(
                """SELECT request_id FROM practice_review_events
                WHERE entry_id=? AND undone_at IS NULL
                ORDER BY reviewed_at DESC, rowid DESC LIMIT 1""",
                (entry_id,),
            ).fetchone()
            if not latest or str(latest["request_id"]) != request_id:
                raise ReviewConflict("Only the latest review attempt can be adjusted")

            outcome = json.loads(event["outcome_json"] or "{}")
            if bool(outcome.get("fluency_overridden")):
                return outcome
            normal_state = outcome.get("normal_state")
            if not bool(outcome.get("fluency_modulated")) or not isinstance(normal_state, dict):
                raise ValueError("This attempt was not modulated for fluency")

            cur_state = conn.execute(
                "SELECT * FROM practice_review_state WHERE entry_id=?",
                (entry_id,),
            ).fetchone()
            if cur_state is None or int(cur_state["version"]) != int(outcome["version"]):
                raise ReviewConflict("This question changed after that attempt; reload it first")
            new_version = int(cur_state["version"]) + 1
            conn.execute(
                """UPDATE practice_review_state
                SET due_at=?, interval_days=?, ease=?, stability=?, difficulty=?, card_state=?,
                    streak=?, lapses=?, review_count=?, last_review_at=?, version=?
                WHERE entry_id=?""",
                (
                    float(normal_state["due_at"]),
                    float(normal_state["interval_days"]),
                    float(normal_state["ease"]),
                    normal_state.get("stability"),
                    normal_state.get("difficulty"),
                    str(normal_state.get("card_state") or "review"),
                    int(normal_state["streak"]),
                    int(normal_state["lapses"]),
                    int(normal_state["review_count"]),
                    float(normal_state["last_review_at"]),
                    new_version,
                    entry_id,
                ),
            )
            outcome.update(
                {
                    "due_at": float(normal_state["due_at"]),
                    "interval_days": float(normal_state["interval_days"]),
                    "ease": float(normal_state["ease"]),
                    "streak": int(normal_state["streak"]),
                    "version": new_version,
                    "rating": "good",
                    "mastered": True,
                    "fluency_modulated": False,
                    "fluency_overridden": True,
                    "fluency_state": "fluent_override",
                }
            )
            from deeptutor.services.cognition.identity import scope_keys
            from deeptutor.services.cognition.practice import record_review, reverse_review

            user, workspace = scope_keys(None, None)
            reverse_review(
                conn, user_id=user, workspace_id=workspace, request_id=request_id, now=now
            )
            snapshot = {}
            if entry is not None:
                record_review(
                    conn,
                    user_id=user,
                    workspace_id=workspace,
                    entry=entry,
                    request_id=request_id,
                    rating="good",
                    outcome=outcome,
                    now=now,
                    revision="fluency_override",
                )
            conn.execute(
                "UPDATE practice_review_events SET rating='good', outcome_json=?, mastery_undo_json=? WHERE request_id=?",
                (json.dumps(outcome), json.dumps(snapshot), request_id),
            )
        from deeptutor.services.cognition.outbox import drain_cognitive_outbox

        drain_cognitive_outbox(self.db_path, user_id=user, workspace_id=workspace)
        return outcome

    # ---- T15 corrections ---------------------------------------------------
    APPEAL_REASONS = {"condition_missing", "calculation_error", "proof_gap", "other"}

    def undo(
        self,
        entry_id: int,
        request_id: str,
        now: float | None = None,
        *,
        owner_id: str = "local",
        workspace_id: str = "",
    ) -> dict:
        """Revert the most recent recorded attempt (§T15 「撤销误操作」).

        Only the latest live attempt can be undone: earlier snapshots are
        behind it, and restoring them would rewrite history the learner can
        still see in the log.
        """
        now = time.time() if now is None else validate_review_time(now)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            ensure_review_sequence(conn)
            from deeptutor.services.cognition.practice import assert_entry_accessible

            assert_entry_accessible(conn, entry_id)
            event = conn.execute(
                "SELECT * FROM practice_review_events WHERE request_id=?", (request_id,)
            ).fetchone()
            if not event or event["entry_id"] != entry_id:
                raise LookupError("This attempt was not found for this question")
            if event["undone_at"] is not None:
                # The first response may have been lost after commit. Return
                # the same fields from the current snapshot without undoing
                # any newer work or replaying an obsolete reward total.
                from .feedback_engine import get_momentum_state

                current = conn.execute(
                    "SELECT due_at, review_count FROM practice_review_state WHERE entry_id=?",
                    (entry_id,),
                ).fetchone()
                return {
                    "undone": True,
                    "already_undone": True,
                    "entry_id": entry_id,
                    "restored": current is not None,
                    "due_at": current["due_at"] if current else None,
                    "review_count": current["review_count"] if current else 0,
                    "momentum_state": get_momentum_state(
                        conn, owner_id=owner_id, workspace_id=workspace_id,
                    ),
                }
            latest = conn.execute(
                "SELECT request_id FROM practice_review_events"
                " WHERE entry_id=? AND undone_at IS NULL ORDER BY rowid DESC LIMIT 1",
                (entry_id,),
            ).fetchone()
            if not latest or latest["request_id"] != request_id:
                raise ReviewConflict("Only the most recent attempt can be undone")
            state = conn.execute(
                "SELECT * FROM practice_review_state WHERE entry_id=?", (entry_id,)
            ).fetchone()
            if state and int(state["version"]) != int(
                json.loads(event["outcome_json"]).get("version", state["version"])
            ):
                # A later edit invalidated the question; keep the version guard
                # so undo cannot resurrect a schedule computed for old text.
                raise ReviewConflict("This question changed after that attempt; reload it first")
            event_outcome = json.loads(event["outcome_json"] or "{}")
            is_cram_event = bool(
                (event["is_cram"] if "is_cram" in event.keys() else 0)
                or event_outcome.get("cram_only")
            )
            if is_cram_event:
                conn.execute(
                    "UPDATE practice_review_events SET undone_at=? WHERE request_id=?",
                    (now, request_id),
                )
                from .feedback_engine import get_momentum_state

                return {
                    "undone": True,
                    "already_undone": False,
                    "cram_only": True,
                    "entry_id": entry_id,
                    "restored": False,
                    "due_at": state["due_at"] if state else None,
                    "review_count": state["review_count"] if state else 0,
                    "momentum_state": get_momentum_state(
                        conn, owner_id=owner_id, workspace_id=workspace_id,
                    ),
                }
            gate_id = event_outcome.get("closed_book_retest_id")
            if gate_id:
                from .closed_book import refresh_materialized_gate

                gate = conn.execute(
                    "SELECT kc_id,material_id FROM practice_closed_book_retests WHERE retest_id=? AND entry_id=?",
                    (gate_id, entry_id),
                ).fetchone()
                if gate:
                    conn.execute(
                        "DELETE FROM practice_closed_book_retests WHERE retest_id=?", (gate_id,)
                    )
                    refresh_materialized_gate(conn, gate["kc_id"], gate["material_id"], now)
            _ensure_review_state_columns(conn)
            ensure_implicit_credit_schema(conn)
            prev_state = json.loads(event["prev_state_json"]) if event["prev_state_json"] else None
            if prev_state:
                conn.execute(
                    """INSERT INTO practice_review_state(entry_id, is_mistake, first_wrong_at,
                        due_at, interval_days, ease, stability, difficulty, card_state,
                        streak, lapses, review_count, last_review_at, version,
                        effective_anchor_at, last_explicit_stability, consecutive_implicit_count)
                    VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(entry_id) DO UPDATE SET is_mistake=excluded.is_mistake,
                        first_wrong_at=excluded.first_wrong_at, due_at=excluded.due_at,
                        interval_days=excluded.interval_days, ease=excluded.ease,
                        stability=excluded.stability, difficulty=excluded.difficulty,
                        card_state=excluded.card_state,
                        streak=excluded.streak, lapses=excluded.lapses,
                        review_count=excluded.review_count, last_review_at=excluded.last_review_at,
                        version=excluded.version,
                        effective_anchor_at=excluded.effective_anchor_at,
                        last_explicit_stability=excluded.last_explicit_stability,
                        consecutive_implicit_count=excluded.consecutive_implicit_count""",
                    (
                        entry_id,
                        prev_state["is_mistake"],
                        prev_state["first_wrong_at"],
                        prev_state["due_at"],
                        prev_state["interval_days"],
                        prev_state["ease"],
                        prev_state.get("stability"),
                        prev_state.get("difficulty"),
                        str(prev_state.get("card_state") or "review"),
                        prev_state["streak"],
                        prev_state["lapses"],
                        prev_state["review_count"],
                        prev_state["last_review_at"],
                        prev_state["version"],
                        prev_state.get("effective_anchor_at"),
                        prev_state.get("last_explicit_stability"),
                        int(prev_state.get("consecutive_implicit_count") or 0),
                    ),
                )
            else:
                conn.execute("DELETE FROM practice_review_state WHERE entry_id=?", (entry_id,))
            if event["resolved_before"] is not None:
                conn.execute(
                    "UPDATE notebook_entries SET resolved=? WHERE id=?",
                    (int(event["resolved_before"]), entry_id),
                )
            if event["mastery_undo_json"] is not None and event["response_time_ms"] is not None:
                conn.execute(
                    "UPDATE notebook_entries SET response_time=? WHERE id=?",
                    (event["response_time_before"], entry_id),
                )
            conn.execute(
                "UPDATE practice_review_events SET undone_at=? WHERE request_id=?",
                (now, request_id),
            )
            # Revert only the schedule still owned by this credit in reverse ID order. A later
            # prerequisite review, edit or deferment owns its current state.
            credits = conn.execute(
                """SELECT id, target_entry_id, prev_due_at, new_due_at,
                          prev_effective_anchor_at, prev_stability, prev_implicit_count,
                          target_version
                   FROM practice_implicit_credit_events
                   WHERE source_request_id=? AND source_entry_id=? AND revoked_at IS NULL
                   ORDER BY id DESC""",
                (request_id, entry_id),
            ).fetchall()
            for credit in credits:
                prev_s = credit["prev_stability"]
                conn.execute(
                    """UPDATE practice_review_state
                       SET due_at=?,
                           effective_anchor_at=?,
                           stability=CASE WHEN ? IS NOT NULL THEN ? ELSE stability END,
                           consecutive_implicit_count=?,
                           version=version+1
                       WHERE entry_id=? AND due_at=? AND version=?""",
                    (
                        credit["prev_due_at"],
                        credit["prev_effective_anchor_at"],
                        prev_s,
                        prev_s,
                        int(credit["prev_implicit_count"] or 0),
                        credit["target_entry_id"],
                        credit["new_due_at"],
                        credit["target_version"],
                    ),
                )
            if credits:
                conn.execute(
                    """UPDATE practice_implicit_credit_events SET revoked_at=?
                       WHERE source_request_id=? AND source_entry_id=? AND revoked_at IS NULL""",
                    (now, request_id, entry_id),
                )
            from .feedback_engine import void_attempt_feedback

            momentum_state = void_attempt_feedback(
                conn,
                owner_id=owner_id,
                workspace_id=workspace_id,
                request_id=request_id,
                now=now,
            )
            from deeptutor.services.cognition.practice import reverse_review

            reverse_review(
                conn, user_id=owner_id, workspace_id=workspace_id, request_id=request_id, now=now
            )
            restored = dict(prev_state) if prev_state else None
        from deeptutor.services.cognition.outbox import drain_cognitive_outbox

        drain_cognitive_outbox(self.db_path, user_id=owner_id, workspace_id=workspace_id)
        return {
            "undone": True,
            "already_undone": False,
            "entry_id": entry_id,
            "restored": restored is not None,
            "due_at": restored["due_at"] if restored else None,
            "review_count": restored["review_count"] if restored else 0,
            "momentum_state": momentum_state,
        }

    def appeal(
        self,
        entry_id: int,
        reason: str,
        note: str,
        request_id: str = "",
        answer: str = "",
        now: float | None = None,
    ) -> dict:
        """Record 「我认为判错了」 without touching the verdict (§T15).

        The disputed answer and verdict are copied into the appeal row, so a
        later re-review, undo or question edit cannot rewrite what the learner
        was actually looking at when they disagreed.
        """
        reason = reason if reason in self.APPEAL_REASONS else "other"
        now = time.time() if now is None else now
        with self.connect() as conn:
            entry = conn.execute(
                """SELECT n.* FROM notebook_entries n LEFT JOIN sessions s ON s.id=n.session_id
                WHERE n.id=? AND (n.session_id IS NULL OR s.deleted_at IS NULL)""",
                (entry_id,),
            ).fetchone()
            if not entry:
                raise LookupError("Question not found")
            event = None
            if request_id:
                event = conn.execute(
                    "SELECT * FROM practice_review_events WHERE request_id=?", (request_id,)
                ).fetchone()
                if not event or event["entry_id"] != entry_id:
                    raise LookupError("This attempt was not found for this question")
            outcome = json.loads(event["outcome_json"]) if event else {}
            if event:
                original_answer = event["answer"]
                original_rating = event["rating"]
                original_correct = outcome.get("correct")
            else:
                from .answers import check_answer

                original_answer = answer
                original_rating = ""
                original_correct = check_answer(dict(entry), answer)
            appeal_id = uuid.uuid4().hex
            conn.execute(
                """INSERT INTO practice_appeals(id, entry_id, review_request_id, original_answer,
                    original_rating, original_correct, original_outcome_json, reason, note, status,
                    created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)""",
                (
                    appeal_id,
                    entry_id,
                    request_id,
                    original_answer,
                    original_rating,
                    None if original_correct is None else int(bool(original_correct)),
                    json.dumps(outcome),
                    reason,
                    note[:2000],
                    now,
                ),
            )
        return {
            "id": appeal_id,
            "entry_id": entry_id,
            "reason": reason,
            "note": note[:2000],
            "original_answer": original_answer,
            "original_rating": original_rating,
            "original_correct": original_correct,
            "status": "open",
            "created_at": now,
        }

    def list_appeals(self, entry_id: int, limit: int = 20) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM practice_appeals WHERE entry_id=? ORDER BY created_at DESC LIMIT ?",
                (entry_id, max(1, min(int(limit), 100))),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "entry_id": row["entry_id"],
                "reason": row["reason"],
                "note": row["note"],
                "original_answer": row["original_answer"],
                "original_rating": row["original_rating"],
                "original_correct": (
                    None
                    if row["original_correct"] is None
                    else bool(row["original_correct"])
                ),
                "status": row["status"],
                "created_at": row["created_at"],
                "resolved_at": row["resolved_at"],
            }
            for row in rows
        ]

    def import_matcher(self):
        with self.connect() as conn:
            return _ImportMatches(conn).lookup

    def stage_import(
        self, filename: str, target: str, questions: list[dict], course_id: str = ""
    ) -> str:
        token, now = uuid.uuid4().hex, time.time()
        with self.connect() as conn:
            conn.execute(
                "DELETE FROM practice_imports WHERE created_at < ? AND result_json IS NULL",
                (now - DAY,),
            )
            conn.execute(
                "INSERT INTO practice_imports VALUES(?, ?, ?, ?, ?, NULL)",
                (
                    token,
                    filename[:200],
                    target,
                    json.dumps(
                        {"questions": questions, "course_id": course_id}, ensure_ascii=False
                    ),
                    now,
                ),
            )
        return token

    def commit_import(self, token: str, *, include_entry_ids: bool = False) -> dict:
        now = time.time()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            staged = conn.execute(
                "SELECT * FROM practice_imports WHERE token=?", (token,)
            ).fetchone()
            if not staged:
                raise LookupError("Import preview not found. Select the file again.")
            if staged["result_json"]:
                result = json.loads(staged["result_json"])
                if not include_entry_ids:
                    result.pop("entry_ids", None)
                return result
            if now - staged["created_at"] > DAY:
                raise ValueError("Import preview expired. Select the file again.")
            payload = json.loads(staged["payload_json"])
            questions = payload if isinstance(payload, list) else payload["questions"]
            # All practice-file imports share one durable origin namespace.
            # ``question_id`` is a content hash, so re-importing the same
            # question remains idempotent without tying ownership to an
            # ephemeral preview receipt or a synthetic chat session.
            origin_ref = "practice-import"
            created, skipped = 0, 0
            entry_ids = []
            from deeptutor.services.deterministic_sync import DeterministicSyncStore
            from deeptutor.services.practice.importing import MAX_ROWS
            from deeptutor.services.practice.learner_model import assign_canonical_kc_in_conn
            from deeptutor.services.practice.sync_identity import entry_sync_key, legacy_sync_key

            matches = _ImportMatches(conn)
            anki_events_to_replay: list[dict[str, Any]] = []
            rating_map = {1: "again", 2: "hard", 3: "good", 4: "easy"}

            for question in questions:
                matched = matches.lookup(question)
                if matched is not None:
                    entry_id, matched_sync_key = matched
                    skipped += 1
                    entry_ids.append(entry_id)
                else:
                    if question.get("_existing_match_only"):
                        raise ValueError("A matched card has changed. Preview the deck again.")
                    if created >= MAX_ROWS:
                        raise ValueError(f"Preview exceeds the {MAX_ROWS} new card limit.")
                    kc_id = ""
                    try:
                        kc_id, _ = assign_canonical_kc_in_conn(
                            conn,
                            raw_tag=str(question.get("knowledge_point_id") or ""),
                            question=str(question.get("question") or ""),
                            explanation=str(question.get("explanation") or ""),
                            section_title=str(question.get("section_title") or ""),
                            material_title=str(staged["filename"] or ""),
                            tags=list(question.get("tags") or []),
                        )
                    except Exception:  # noqa: BLE001
                        kc_id = ""
                    cursor = conn.execute(
                        """
                        INSERT OR IGNORE INTO notebook_entries(
                            session_id, origin_type, origin_ref, question_id, question, question_type,
                            options_json, correct_answer, explanation, difficulty, user_answer, source,
                            result, assessment_type, created_at, updated_at, material_title, material_id,
                            knowledge_point_id)
                        VALUES(NULL, 'external_import', ?, ?, ?, ?, ?, ?, ?, ?, ?, 'import', ?, 'quiz', ?, ?, ?, ?, ?)
                    """,
                        (
                            origin_ref,
                            question["question_id"],
                            question["question"],
                            question["question_type"],
                            json.dumps(question["options"], ensure_ascii=False),
                            question["correct_answer"],
                            question["explanation"],
                            question["difficulty"],
                            question["user_answer"],
                            "incorrect" if staged["target"] == "mistakes" else "ungraded",
                            now,
                            now,
                            staged["filename"],
                            "import:" + token,
                            kc_id,
                        ),
                    )
                    created += cursor.rowcount
                    skipped += 1 - cursor.rowcount
                    entry_id = conn.execute(
                        """SELECT id FROM notebook_entries
                        WHERE origin_type='external_import' AND origin_ref=?
                          AND question_id=? AND turn_id=''""",
                        (origin_ref, question["question_id"]),
                    ).fetchone()[0]
                    inserted_identity = {
                        "origin_type": "external_import",
                        "origin_ref": origin_ref,
                        "turn_id": "",
                        "question_id": question["question_id"],
                        "question": question["question"],
                    }
                    matched_sync_key = entry_sync_key(inserted_identity)
                    matches.add(
                        entry_id,
                        matched_sync_key,
                        question["question_id"],
                        True,
                        aliases={matched_sync_key, legacy_sync_key(inserted_identity)},
                    )
                    entry_ids.append(entry_id)
                    if cursor.rowcount and question.get("deck_path"):
                        # Preserve provenance before discarding the staged payload. Imported
                        # values are descriptive only, never local material IDs or ACLs.
                        conn.execute(
                            """INSERT INTO practice_anki_sources
                               (entry_id, deck_name, citation, source, sync_key) VALUES(?, ?, ?, ?, ?)""",
                            (
                                entry_id,
                                "::".join(question["deck_path"]),
                                question.get("citation", ""),
                                question.get("source", ""),
                                question.get("lucern_sync_key", ""),
                            ),
                        )

                # A learner can add an existing bank item to the mistake
                # queue without rewriting its source or any prior reviews.
                if staged["target"] == "mistakes":
                    conn.execute(
                        "INSERT OR IGNORE INTO practice_review_state(entry_id, first_wrong_at, due_at) VALUES(?, ?, ?)",
                        (entry_id, now, now + DAY),
                    )
                    conn.execute(
                        """UPDATE practice_review_state SET is_mistake=1, first_wrong_at=?,
                            due_at=?, interval_days=1, version=version+1
                            WHERE entry_id=? AND is_mistake=0 AND review_count=0""",
                        (now, now + DAY, entry_id),
                    )
                for tag in question.get("tags") or []:
                    conn.execute(
                        "INSERT OR IGNORE INTO notebook_categories(name, created_at) VALUES(?, ?)",
                        (tag, now),
                    )
                    conn.execute(
                        "INSERT OR IGNORE INTO notebook_entry_categories(entry_id, category_id) SELECT ?, id FROM notebook_categories WHERE name=?",
                        (entry_id, tag),
                    )

                for rev in question.get("anki_revlog_events") or []:
                    if not isinstance(rev, dict):
                        continue
                    rev_type = int(rev.get("type") if rev.get("type") is not None else 1)
                    ease_val = int(rev.get("ease") or 0)
                    if rev_type == 4 or ease_val not in rating_map:
                        continue
                    is_cram = bool(rev.get("is_cram") or rev_type == 3)
                    rev_ms = int(rev.get("rev_ms") or 0)
                    req_id = (
                        "anki:"
                        + hashlib.sha256(
                            f"{matched_sync_key}|{rev_ms}|{ease_val}".encode("utf-8")
                        ).hexdigest()[:20]
                    )
                    reviewed_at = float(rev_ms) / 1000.0 if rev_ms > 0 else now
                    outcome_obj = {
                        "source": "anki_apkg",
                        "review_source": "anki_apkg",
                        "self_report": True,
                        "trust_tier": "L1_flashcard",
                        "grading_tier": "self_report",
                        "cram_only": is_cram,
                        "is_cram": is_cram,
                    }
                    anki_events_to_replay.append(
                        {
                            "request_id": req_id,
                            "entry_id": entry_id,
                            "sync_key": matched_sync_key,
                            "rating": rating_map[ease_val],
                            "answer": "",
                            "reviewed_at": reviewed_at,
                            "outcome_json": json.dumps(outcome_obj, ensure_ascii=False, separators=(",", ":")),
                            "is_cram": 1 if is_cram else 0,
                        }
                    )

            result: dict[str, Any] = {
                "created": created,
                "duplicates": skipped,
                "total": created + skipped,
                "entry_ids": entry_ids,
            }
            if not anki_events_to_replay:
                conn.execute(
                    "UPDATE practice_imports SET result_json=?, payload_json='[]' WHERE token=?",
                    (json.dumps(result), token),
                )

        if anki_events_to_replay:
            revlog_imported, _ = DeterministicSyncStore(
                db_path=self.db_path,
                blobs_dir=self.db_path.parent / "sync_blobs",
            ).replay_fsrs_revlog_idempotent(
                anki_events_to_replay,
                session_db_path=self.db_path,
            )
            result["revlog_imported"] = revlog_imported
            with self.connect() as conn2:
                conn2.execute("BEGIN IMMEDIATE")
                conn2.execute(
                    "UPDATE practice_imports SET result_json=?, payload_json='[]' WHERE token=?",
                    (json.dumps(result), token),
                )
        if not include_entry_ids:
            result.pop("entry_ids", None)
        return result
