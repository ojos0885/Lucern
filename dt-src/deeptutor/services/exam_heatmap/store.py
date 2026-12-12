"""SQLite persistence for Exam Heatmap paper sets, parse jobs, checkpoints, evidence, and ROI snapshots."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import time
from typing import Any
import uuid

from deeptutor.services.path_service import get_path_service
from deeptutor.services.storage.sqlite_conn import open_sqlite
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry, read_database

from .models import build_exam_evidence_pdf_anchor, confidence_tier_from_score

EXAM_HEATMAP_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS exam_paper_sets (
    set_id              TEXT PRIMARY KEY,
    user_id             TEXT NOT NULL DEFAULT 'local',
    workspace_id        TEXT NOT NULL DEFAULT 'default',
    name                TEXT NOT NULL,
    target_scope_kind   TEXT NOT NULL CHECK (target_scope_kind IN ('atlas_subject', 'custom_path')),
    target_scope_id     TEXT NOT NULL,
    kaoyan_track        TEXT CHECK (kaoyan_track IS NULL OR kaoyan_track IN ('M1', 'M2', 'M3')),
    created_at          REAL NOT NULL,
    updated_at          REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS exam_paper_set_members (
    set_id              TEXT NOT NULL REFERENCES exam_paper_sets(set_id) ON DELETE CASCADE,
    material_id         TEXT NOT NULL,
    exam_year           INTEGER CHECK (exam_year IS NULL OR exam_year BETWEEN 1980 AND 2100),
    paper_label         TEXT NOT NULL DEFAULT '',
    parse_status        TEXT NOT NULL DEFAULT 'pending'
                        CHECK (parse_status IN ('pending','running','paused_memory','completed','partial_ocr','failed','cancelled')),
    added_at            REAL NOT NULL,
    PRIMARY KEY (set_id, material_id)
);

CREATE TABLE IF NOT EXISTS exam_parse_jobs (
    job_id              TEXT PRIMARY KEY,
    set_id              TEXT NOT NULL REFERENCES exam_paper_sets(set_id) ON DELETE CASCADE,
    status              TEXT NOT NULL CHECK (status IN ('queued','running','paused_memory','paused_user','completed','failed','cancelled')),
    total_pages         INTEGER NOT NULL DEFAULT 0,
    processed_pages     INTEGER NOT NULL DEFAULT 0,
    ocr_needed_pages    INTEGER NOT NULL DEFAULT 0,
    extracted_questions INTEGER NOT NULL DEFAULT 0,
    last_error          TEXT,
    started_at          REAL,
    updated_at          REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS exam_parse_page_checkpoints (
    job_id              TEXT NOT NULL REFERENCES exam_parse_jobs(job_id) ON DELETE CASCADE,
    material_id         TEXT NOT NULL,
    page_1based         INTEGER NOT NULL CHECK (page_1based >= 1),
    page_status         TEXT NOT NULL CHECK (page_status IN ('done','needs_ocr','skipped_empty','failed')),
    open_question_json  TEXT,
    updated_at          REAL NOT NULL,
    PRIMARY KEY (job_id, material_id, page_1based)
);

CREATE TABLE IF NOT EXISTS exam_freq_evidence (
    evidence_id         TEXT PRIMARY KEY,
    set_id              TEXT NOT NULL REFERENCES exam_paper_sets(set_id) ON DELETE CASCADE,
    source_doc_id       TEXT NOT NULL,
    filename            TEXT NOT NULL,
    exam_year           INTEGER NOT NULL CHECK (exam_year BETWEEN 1980 AND 2100),
    question_no         TEXT NOT NULL,
    question_type       TEXT NOT NULL CHECK (question_type IN ('choice','fill','essay','proof','outline_item','unknown')),
    page_1based         INTEGER NOT NULL CHECK (page_1based >= 1),
    continuation_pages  TEXT NOT NULL DEFAULT '[]',
    bbox_norm_json      TEXT,
    quote_snippet       TEXT NOT NULL DEFAULT '',
    points              REAL NOT NULL CHECK (points > 0),
    points_source       TEXT NOT NULL CHECK (points_source IN ('explicit','section_header','inferred_default','user_verified')),
    mapped_kc_id        TEXT,
    secondary_kc_ids    TEXT NOT NULL DEFAULT '[]',
    mapping_confidence  REAL NOT NULL CHECK (mapping_confidence BETWEEN 0.0 AND 1.0),
    confidence_tier     TEXT NOT NULL CHECK (confidence_tier IN ('high','medium','low')),
    mapping_source      TEXT NOT NULL CHECK (mapping_source IN ('deterministic_bm25','llm_top8_disambig','user_verified')),
    verified_by_user    INTEGER NOT NULL DEFAULT 0 CHECK (verified_by_user IN (0, 1)),
    is_archived         INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
    created_at          REAL NOT NULL,
    updated_at          REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_exam_evidence_set_kc
    ON exam_freq_evidence(set_id, mapped_kc_id, confidence_tier) WHERE is_archived = 0;
CREATE INDEX IF NOT EXISTS idx_exam_evidence_doc_page
    ON exam_freq_evidence(source_doc_id, page_1based);

CREATE TABLE IF NOT EXISTS exam_roi_snapshots (
    snapshot_id         TEXT PRIMARY KEY,
    user_id             TEXT NOT NULL DEFAULT 'local',
    workspace_id        TEXT NOT NULL DEFAULT 'default',
    subject_id          TEXT NOT NULL,
    iso_week            TEXT NOT NULL,
    days_to_exam        INTEGER,
    q1_goldmine_count   INTEGER NOT NULL,
    q2_guard_count      INTEGER NOT NULL,
    q3_defer_count      INTEGER NOT NULL,
    q4_ballast_count    INTEGER NOT NULL,
    weighted_readiness  REAL NOT NULL,
    top_improved_kcs    TEXT NOT NULL DEFAULT '[]',
    captured_at         REAL NOT NULL,
    UNIQUE (user_id, workspace_id, subject_id, iso_week)
);
"""


class ParseJobConflictError(RuntimeError):
    """Raised when attempting to start a parse job while another job is active (max_concurrent_jobs=1)."""

    def __init__(self, active_job_id: str) -> None:
        self.active_job_id = str(active_job_id)
        super().__init__(f"Parse job {self.active_job_id} is already running")


def default_exam_heatmap_db_path() -> Path:
    return (
        get_path_service().get_workspace_dir()
        / "learning"
        / "exam_heatmap"
        / "exam_heatmap.sqlite3"
    )


def resolve_scope_keys(
    user_id: str | None = None,
    workspace_id: str | None = None,
) -> tuple[str, str]:
    try:
        from deeptutor.services.cognition.identity import scope_keys

        uid, ws = scope_keys(user_id, workspace_id)
        return str(uid or "local"), str(ws or "default")
    except Exception:
        return str(user_id or "local"), str(workspace_id or "default")


class ExamHeatmapStore:
    """Transactional SQLite store for Exam Heatmap state."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else default_exam_heatmap_db_path()
        SQLiteStoreRegistry.initialize(self.db_path, "exam_heatmap", 1, self._init_schema)

    def _init_schema(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with open_sqlite(self.db_path) as conn:
            conn.executescript(EXAM_HEATMAP_SCHEMA_SQL)

    def _connect(self):
        return open_sqlite(self.db_path, row_factory=sqlite3.Row)

    # ---- Sets & Members -------------------------------------------------

    def create_set(
        self,
        *,
        name: str,
        target_scope_kind: str,
        target_scope_id: str,
        kaoyan_track: str | None = None,
        members: list[dict[str, Any]] | None = None,
        user_id: str | None = None,
        workspace_id: str | None = None,
    ) -> dict[str, Any]:
        uid, ws = resolve_scope_keys(user_id, workspace_id)
        now = time.time()
        set_id = f"eps_{uuid.uuid4().hex[:12]}"
        norm_track = kaoyan_track.strip().upper() if isinstance(kaoyan_track, str) and kaoyan_track.strip() else None
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                INSERT INTO exam_paper_sets (
                    set_id, user_id, workspace_id, name, target_scope_kind,
                    target_scope_id, kaoyan_track, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    set_id,
                    uid,
                    ws,
                    str(name).strip(),
                    target_scope_kind,
                    str(target_scope_id).strip(),
                    norm_track,
                    now,
                    now,
                ),
            )
            for idx, m in enumerate(members or []):
                mid = str(m.get("material_id") or "").strip()
                if not mid:
                    continue
                ey = m.get("exam_year")
                label = str(m.get("paper_label") or "")
                conn.execute(
                    """
                    INSERT OR REPLACE INTO exam_paper_set_members (
                        set_id, material_id, exam_year, paper_label, parse_status, added_at
                    ) VALUES (?, ?, ?, ?, 'pending', ?)
                    """,
                    (set_id, mid, int(ey) if ey is not None else None, label, now + idx * 1e-4),
                )
        return self.get_set_summary(set_id, user_id=uid, workspace_id=ws)  # type: ignore[return-value]

    def list_sets(
        self,
        *,
        scope_kind: str | None = None,
        scope_id: str | None = None,
        user_id: str | None = None,
        workspace_id: str | None = None,
    ) -> list[dict[str, Any]]:
        uid, ws = resolve_scope_keys(user_id, workspace_id)
        clauses = ["s.user_id = ?", "s.workspace_id = ?"]
        params: list[Any] = [uid, ws]
        if scope_kind:
            clauses.append("s.target_scope_kind = ?")
            params.append(scope_kind)
        if scope_id:
            clauses.append("s.target_scope_id = ?")
            params.append(scope_id)
        where = " AND ".join(clauses)
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT s.set_id
                FROM exam_paper_sets s
                WHERE {where}
                ORDER BY s.updated_at DESC, s.created_at DESC
                """,
                params,
            ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            summary = self.get_set_summary(str(row["set_id"]), user_id=uid, workspace_id=ws)
            if summary is not None:
                out.append(summary)
        return out

    @staticmethod
    def _assert_scope_match(
        row_user_id: Any,
        row_workspace_id: Any,
        *,
        user_id: str | None = None,
        workspace_id: str | None = None,
    ) -> None:
        uid, ws = resolve_scope_keys(user_id, workspace_id)
        if str(row_user_id or "local") != uid or str(row_workspace_id or "default") != ws:
            raise PermissionError("Exam heatmap resource does not belong to the active user/workspace scope.")

    def get_set(
        self,
        set_id: str,
        *,
        scoped: bool = True,
        user_id: str | None = None,
        workspace_id: str | None = None,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM exam_paper_sets WHERE set_id = ?",
                (str(set_id),),
            ).fetchone()
            if row is None:
                return None
            if scoped:
                self._assert_scope_match(
                    row["user_id"],
                    row["workspace_id"],
                    user_id=user_id,
                    workspace_id=workspace_id,
                )
            return dict(row)

    def get_set_summary(
        self,
        set_id: str,
        *,
        scoped: bool = True,
        user_id: str | None = None,
        workspace_id: str | None = None,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            srow = conn.execute(
                "SELECT * FROM exam_paper_sets WHERE set_id = ?",
                (str(set_id),),
            ).fetchone()
            if srow is None:
                return None
            if scoped:
                self._assert_scope_match(
                    srow["user_id"],
                    srow["workspace_id"],
                    user_id=user_id,
                    workspace_id=workspace_id,
                )
            member_rows = conn.execute(
                """
                SELECT material_id FROM exam_paper_set_members
                WHERE set_id = ?
                ORDER BY added_at ASC, material_id ASC
                """,
                (str(set_id),),
            ).fetchall()
            member_material_ids = [str(r["material_id"]) for r in member_rows]
            member_count = len(member_material_ids)
            parsed_count = int(
                conn.execute(
                    "SELECT COUNT(*) FROM exam_freq_evidence WHERE set_id = ? AND is_archived = 0",
                    (str(set_id),),
                ).fetchone()[0]
            )
            inbox_count = int(
                conn.execute(
                    """
                    SELECT COUNT(*) FROM exam_freq_evidence
                    WHERE set_id = ? AND is_archived = 0 AND confidence_tier IN ('low', 'medium')
                    """,
                    (str(set_id),),
                ).fetchone()[0]
            )
            latest_job = conn.execute(
                """
                SELECT job_id FROM exam_parse_jobs
                WHERE set_id = ?
                ORDER BY updated_at DESC
                LIMIT 1
                """,
                (str(set_id),),
            ).fetchone()
            return {
                "set_id": str(srow["set_id"]),
                "user_id": str(srow["user_id"]),
                "workspace_id": str(srow["workspace_id"]),
                "name": str(srow["name"]),
                "target_scope_kind": str(srow["target_scope_kind"]),
                "target_scope_id": str(srow["target_scope_id"]),
                "kaoyan_track": srow["kaoyan_track"],
                "member_count": member_count,
                "member_material_ids": member_material_ids,
                "parsed_evidence_count": parsed_count,
                "unmapped_inbox_count": inbox_count,
                "latest_job_id": str(latest_job["job_id"]) if latest_job else None,
                "created_at": float(srow["created_at"]),
                "updated_at": float(srow["updated_at"]),
            }

    def get_set_members(self, set_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM exam_paper_set_members
                WHERE set_id = ?
                ORDER BY added_at ASC
                """,
                (str(set_id),),
            ).fetchall()
            return [dict(r) for r in rows]

    def update_member_status(self, set_id: str, material_id: str, parse_status: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE exam_paper_set_members
                SET parse_status = ?
                WHERE set_id = ? AND material_id = ?
                """,
                (parse_status, str(set_id), str(material_id)),
            )

    # ---- Parse Jobs & Checkpoints ---------------------------------------

    def create_parse_job(
        self,
        set_id: str,
        *,
        total_pages: int = 0,
    ) -> dict[str, Any]:
        now = time.time()
        job_id = f"epj_{uuid.uuid4().hex[:12]}"
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            active = conn.execute(
                """
                SELECT job_id FROM exam_parse_jobs
                WHERE status IN ('queued', 'running')
                ORDER BY updated_at DESC
                LIMIT 1
                """
            ).fetchone()
            if active is not None:
                raise ParseJobConflictError(str(active["job_id"]))
            conn.execute(
                """
                INSERT INTO exam_parse_jobs (
                    job_id, set_id, status, total_pages, processed_pages,
                    ocr_needed_pages, extracted_questions, last_error, started_at, updated_at
                ) VALUES (?, ?, 'queued', ?, 0, 0, 0, NULL, NULL, ?)
                """,
                (job_id, str(set_id), max(0, int(total_pages)), now),
            )
        return self.get_job(job_id)  # type: ignore[return-value]

    def get_job(
        self,
        job_id: str,
        *,
        scoped: bool = True,
        user_id: str | None = None,
        workspace_id: str | None = None,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT j.*, s.user_id AS set_user_id, s.workspace_id AS set_workspace_id
                FROM exam_parse_jobs j
                JOIN exam_paper_sets s ON s.set_id = j.set_id
                WHERE j.job_id = ?
                """,
                (str(job_id),),
            ).fetchone()
            if row is None:
                return None
            if scoped:
                self._assert_scope_match(
                    row["set_user_id"],
                    row["set_workspace_id"],
                    user_id=user_id,
                    workspace_id=workspace_id,
                )
            set_id = str(row["set_id"])
            counts_rows = conn.execute(
                """
                SELECT confidence_tier, COUNT(*) AS cnt
                FROM exam_freq_evidence
                WHERE set_id = ? AND is_archived = 0
                GROUP BY confidence_tier
                """,
                (set_id,),
            ).fetchall()
            breakdown = {"high": 0, "medium": 0, "low": 0}
            for cr in counts_rows:
                tier = str(cr["confidence_tier"])
                if tier in breakdown:
                    breakdown[tier] = int(cr["cnt"])
            status = str(row["status"])
            return {
                "job_id": str(row["job_id"]),
                "set_id": set_id,
                "status": status,
                "total_pages": int(row["total_pages"]),
                "processed_pages": int(row["processed_pages"]),
                "ocr_needed_pages": int(row["ocr_needed_pages"]),
                "extracted_questions": int(row["extracted_questions"]),
                "confidence_breakdown": breakdown,
                "last_error": row["last_error"],
                "can_resume": status in {"paused_memory", "paused_user"},
                "started_at": row["started_at"],
                "updated_at": float(row["updated_at"]),
            }

    def resume_parse_job(
        self,
        job_id: str,
        *,
        scoped: bool = True,
        user_id: str | None = None,
        workspace_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Atomically verify scope, check single-job concurrency, and transition paused job to queued."""
        now = time.time()
        resumed = False
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """
                SELECT j.*, s.user_id AS set_user_id, s.workspace_id AS set_workspace_id
                FROM exam_parse_jobs j
                JOIN exam_paper_sets s ON s.set_id = j.set_id
                WHERE j.job_id = ?
                """,
                (str(job_id),),
            ).fetchone()
            if row is None:
                return None
            if scoped:
                self._assert_scope_match(
                    row["set_user_id"],
                    row["set_workspace_id"],
                    user_id=user_id,
                    workspace_id=workspace_id,
                )
            if str(row["status"]) in {"paused_memory", "paused_user"}:
                active = conn.execute(
                    """
                    SELECT job_id FROM exam_parse_jobs
                    WHERE status IN ('queued', 'running') AND job_id != ?
                    LIMIT 1
                    """,
                    (str(job_id),),
                ).fetchone()
                if active is not None:
                    raise ParseJobConflictError(str(active["job_id"]))
                conn.execute(
                    """
                    UPDATE exam_parse_jobs
                    SET status = 'queued', updated_at = ?
                    WHERE job_id = ?
                    """,
                    (now, str(job_id)),
                )
                resumed = True
        job = self.get_job(job_id, scoped=scoped, user_id=user_id, workspace_id=workspace_id)
        if job is not None:
            job["resumed_from_checkpoint"] = resumed
        return job

    def update_job(self, job_id: str, **fields: Any) -> dict[str, Any] | None:
        allowed = {
            "status",
            "total_pages",
            "processed_pages",
            "ocr_needed_pages",
            "extracted_questions",
            "last_error",
            "started_at",
        }
        updates = {k: v for k, v in fields.items() if k in allowed}
        updates["updated_at"] = time.time()
        assignments = ", ".join(f"{k} = ?" for k in updates)
        values = [*updates.values(), str(job_id)]
        with self._connect() as conn:
            conn.execute(
                f"UPDATE exam_parse_jobs SET {assignments} WHERE job_id = ?",
                values,
            )
        return self.get_job(job_id, scoped=False)

    def save_page_checkpoint(
        self,
        *,
        job_id: str,
        material_id: str,
        page_1based: int,
        page_status: str,
        open_question_json: str | None = None,
    ) -> None:
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO exam_parse_page_checkpoints (
                    job_id, material_id, page_1based, page_status, open_question_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id, material_id, page_1based) DO UPDATE SET
                    page_status = excluded.page_status,
                    open_question_json = excluded.open_question_json,
                    updated_at = excluded.updated_at
                """,
                (
                    str(job_id),
                    str(material_id),
                    int(page_1based),
                    page_status,
                    open_question_json,
                    now,
                ),
            )

    def get_page_checkpoints(
        self,
        job_id: str,
        *,
        material_id: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if material_id is not None:
                rows = conn.execute(
                    """
                    SELECT * FROM exam_parse_page_checkpoints
                    WHERE job_id = ? AND material_id = ?
                    ORDER BY page_1based ASC
                    """,
                    (str(job_id), str(material_id)),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM exam_parse_page_checkpoints
                    WHERE job_id = ?
                    ORDER BY material_id ASC, page_1based ASC
                    """,
                    (str(job_id),),
                ).fetchall()
            return [dict(r) for r in rows]

    def get_ocr_needed_pages_for_set(self, set_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT cp.material_id, cp.page_1based, cp.open_question_json, m.paper_label
                FROM exam_parse_page_checkpoints cp
                JOIN exam_parse_jobs j ON j.job_id = cp.job_id
                LEFT JOIN exam_paper_set_members m
                    ON m.set_id = j.set_id AND m.material_id = cp.material_id
                WHERE j.set_id = ?
                  AND j.job_id = (
                      SELECT j2.job_id FROM exam_parse_jobs j2
                      WHERE j2.set_id = ?
                      ORDER BY j2.updated_at DESC
                      LIMIT 1
                  )
                  AND cp.page_status = 'needs_ocr'
                ORDER BY cp.material_id ASC, cp.page_1based ASC
                """,
                (str(set_id), str(set_id)),
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                reason = "needs_ocr"
                raw_meta = r["open_question_json"]
                if raw_meta:
                    try:
                        parsed = json.loads(raw_meta)
                        if isinstance(parsed, dict) and parsed.get("ocr_reason"):
                            reason = str(parsed["ocr_reason"])
                    except Exception:
                        pass
                out.append(
                    {
                        "material_id": str(r["material_id"]),
                        "filename": str(r["paper_label"] or r["material_id"]),
                        "page_1based": int(r["page_1based"]),
                        "reason": reason,
                    }
                )
            return out

    # ---- Evidence & Inbox -----------------------------------------------

    def clear_unverified_evidence(
        self,
        set_id: str,
        *,
        material_id: str | None = None,
    ) -> int:
        with self._connect() as conn:
            if material_id is not None:
                cur = conn.execute(
                    """
                    DELETE FROM exam_freq_evidence
                    WHERE set_id = ? AND source_doc_id = ? AND verified_by_user = 0
                    """,
                    (str(set_id), str(material_id)),
                )
            else:
                cur = conn.execute(
                    """
                    DELETE FROM exam_freq_evidence
                    WHERE set_id = ? AND verified_by_user = 0
                    """,
                    (str(set_id),),
                )
            return int(cur.rowcount or 0)

    def upsert_parsed_evidence(
        self,
        set_id: str,
        records: list[dict[str, Any]],
    ) -> int:
        """Insert or update parsed evidence while NEVER overwriting `verified_by_user = 1` rows."""
        now = time.time()
        inserted_or_updated = 0
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            for rec in records:
                doc_id = str(rec["source_doc_id"])
                q_no = str(rec["question_no"])
                existing = conn.execute(
                    """
                    SELECT evidence_id, verified_by_user
                    FROM exam_freq_evidence
                    WHERE set_id = ? AND source_doc_id = ? AND question_no = ?
                    ORDER BY created_at ASC
                    LIMIT 1
                    """,
                    (str(set_id), doc_id, q_no),
                ).fetchone()
                if existing is not None and int(existing["verified_by_user"] or 0) == 1:
                    # Manual user-verified mapping must NEVER be overwritten by re-parse.
                    continue

                page = rec.get("page_1based")
                if type(page) is not int or page < 1:
                    raise ValueError("Exam evidence requires a known positive page number")

                ev_id = (
                    str(existing["evidence_id"])
                    if existing is not None
                    else str(rec.get("evidence_id") or f"ev_{uuid.uuid4().hex[:12]}")
                )
                cont_json = json.dumps(rec.get("continuation_pages") or [])
                bbox_norm = rec.get("bbox_norm")
                bbox_json = json.dumps(bbox_norm) if bbox_norm is not None else None
                sec_json = json.dumps(rec.get("secondary_kc_ids") or [])
                conf = float(rec.get("mapping_confidence") or 0.0)
                conf = max(0.0, min(1.0, conf))
                tier = str(rec.get("confidence_tier") or confidence_tier_from_score(conf))
                quote = str(rec.get("quote_snippet") or "")[:200]
                if existing is not None:
                    conn.execute(
                        """
                        UPDATE exam_freq_evidence
                        SET filename = ?, exam_year = ?, question_type = ?, page_1based = ?,
                            continuation_pages = ?, bbox_norm_json = ?, quote_snippet = ?,
                            points = ?, points_source = ?, mapped_kc_id = ?, secondary_kc_ids = ?,
                            mapping_confidence = ?, confidence_tier = ?, mapping_source = ?,
                            is_archived = 0, updated_at = ?
                        WHERE evidence_id = ? AND verified_by_user = 0
                        """,
                        (
                            str(rec.get("filename") or doc_id),
                            int(rec["exam_year"]),
                            str(rec.get("question_type") or "unknown"),
                            page,
                            cont_json,
                            bbox_json,
                            quote,
                            max(0.1, float(rec.get("points") or 5.0)),
                            str(rec.get("points_source") or "inferred_default"),
                            rec.get("mapped_kc_id"),
                            sec_json,
                            conf,
                            tier,
                            str(rec.get("mapping_source") or "deterministic_bm25"),
                            now,
                            ev_id,
                        ),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO exam_freq_evidence (
                            evidence_id, set_id, source_doc_id, filename, exam_year,
                            question_no, question_type, page_1based, continuation_pages,
                            bbox_norm_json, quote_snippet, points, points_source,
                            mapped_kc_id, secondary_kc_ids, mapping_confidence,
                            confidence_tier, mapping_source, verified_by_user,
                            is_archived, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)
                        """,
                        (
                            ev_id,
                            str(set_id),
                            doc_id,
                            str(rec.get("filename") or doc_id),
                            int(rec["exam_year"]),
                            q_no,
                            str(rec.get("question_type") or "unknown"),
                            page,
                            cont_json,
                            bbox_json,
                            quote,
                            max(0.1, float(rec.get("points") or 5.0)),
                            str(rec.get("points_source") or "inferred_default"),
                            rec.get("mapped_kc_id"),
                            sec_json,
                            conf,
                            tier,
                            str(rec.get("mapping_source") or "deterministic_bm25"),
                            now,
                            now,
                        ),
                    )
                inserted_or_updated += 1
        return inserted_or_updated

    def get_evidence(
        self,
        evidence_id: str,
        *,
        scoped: bool = True,
        user_id: str | None = None,
        workspace_id: str | None = None,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT e.*, s.user_id AS set_user_id, s.workspace_id AS set_workspace_id
                FROM exam_freq_evidence e
                JOIN exam_paper_sets s ON s.set_id = e.set_id
                WHERE e.evidence_id = ?
                """,
                (str(evidence_id),),
            ).fetchone()
            if row is None:
                return None
            if scoped:
                self._assert_scope_match(
                    row["set_user_id"],
                    row["set_workspace_id"],
                    user_id=user_id,
                    workspace_id=workspace_id,
                )
            return self._row_to_evidence_dict(row)

    def patch_evidence(
        self,
        evidence_id: str,
        *,
        mapped_kc_id: str | None = None,
        secondary_kc_ids: list[str] | None = None,
        points: float | None = None,
        exam_year: int | None = None,
        is_archived: bool | None = None,
        scoped: bool = True,
        user_id: str | None = None,
        workspace_id: str | None = None,
    ) -> dict[str, Any] | None:
        now = time.time()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """
                SELECT e.*, s.user_id AS set_user_id, s.workspace_id AS set_workspace_id
                FROM exam_freq_evidence e
                JOIN exam_paper_sets s ON s.set_id = e.set_id
                WHERE e.evidence_id = ?
                """,
                (str(evidence_id),),
            ).fetchone()
            if row is None:
                return None
            if scoped:
                self._assert_scope_match(
                    row["set_user_id"],
                    row["set_workspace_id"],
                    user_id=user_id,
                    workspace_id=workspace_id,
                )

            next_kc = str(mapped_kc_id).strip() if mapped_kc_id is not None else row["mapped_kc_id"]
            next_sec = (
                json.dumps([str(s).strip() for s in secondary_kc_ids if str(s).strip()])
                if secondary_kc_ids is not None
                else row["secondary_kc_ids"]
            )
            next_points = float(points) if points is not None else float(row["points"])
            next_year = int(exam_year) if exam_year is not None else int(row["exam_year"])
            next_arch = int(bool(is_archived)) if is_archived is not None else int(row["is_archived"])

            conn.execute(
                """
                UPDATE exam_freq_evidence
                SET mapped_kc_id = ?,
                    secondary_kc_ids = ?,
                    points = ?,
                    points_source = 'user_verified',
                    exam_year = ?,
                    is_archived = ?,
                    mapping_confidence = 1.0,
                    confidence_tier = 'high',
                    mapping_source = 'user_verified',
                    verified_by_user = 1,
                    updated_at = ?
                WHERE evidence_id = ?
                """,
                (
                    next_kc,
                    next_sec,
                    next_points,
                    next_year,
                    next_arch,
                    now,
                    str(evidence_id),
                ),
            )
        return self.get_evidence(evidence_id, scoped=scoped, user_id=user_id, workspace_id=workspace_id)

    def get_inbox(
        self,
        set_id: str,
        *,
        tiers: tuple[str, ...] = ("low", "medium"),
        limit: int = 50,
        offset: int = 0,
        scoped: bool = True,
        user_id: str | None = None,
        workspace_id: str | None = None,
    ) -> dict[str, Any]:
        if scoped:
            srow = self.get_set(set_id, scoped=True, user_id=user_id, workspace_id=workspace_id)
            if srow is None:
                raise KeyError(f"Exam paper set not found: {set_id!r}")
        valid_tiers = [t for t in tiers if t in {"high", "medium", "low"}] or ["low", "medium"]
        placeholders = ", ".join("?" for _ in valid_tiers)
        with self._connect() as conn:
            total_pending = int(
                conn.execute(
                    f"""
                    SELECT COUNT(*) FROM exam_freq_evidence
                    WHERE set_id = ? AND is_archived = 0 AND confidence_tier IN ({placeholders})
                    """,
                    [str(set_id), *valid_tiers],
                ).fetchone()[0]
            )
            rows = conn.execute(
                f"""
                SELECT e.*, s.workspace_id AS set_workspace_id
                FROM exam_freq_evidence e
                JOIN exam_paper_sets s ON s.set_id = e.set_id
                WHERE e.set_id = ? AND e.is_archived = 0 AND e.confidence_tier IN ({placeholders})
                ORDER BY
                    CASE e.confidence_tier WHEN 'low' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END,
                    e.exam_year DESC,
                    e.page_1based ASC,
                    e.question_no ASC
                LIMIT ? OFFSET ?
                """,
                [str(set_id), *valid_tiers, max(1, int(limit)), max(0, int(offset))],
            ).fetchall()
        items = [self._row_to_evidence_dict(r) for r in rows]
        ocr_pages = self.get_ocr_needed_pages_for_set(set_id)
        return {
            "set_id": str(set_id),
            "total_pending": total_pending,
            "ocr_needed_pages": ocr_pages,
            "items": items,
        }

    def list_heatmap_evidence(self, set_id: str) -> list[dict[str, Any]]:
        """Return active high/medium evidence for heatmap aggregation (excludes low & archived)."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT e.*, s.workspace_id AS set_workspace_id
                FROM exam_freq_evidence e
                JOIN exam_paper_sets s ON s.set_id = e.set_id
                WHERE e.set_id = ?
                  AND e.is_archived = 0
                  AND e.confidence_tier IN ('high', 'medium')
                  AND e.mapped_kc_id IS NOT NULL
                ORDER BY e.exam_year DESC, e.page_1based ASC, e.question_no ASC
                """,
                (str(set_id),),
            ).fetchall()
        return [self._row_to_evidence_dict(r) for r in rows]

    def list_all_set_evidence(self, set_id: str) -> list[dict[str, Any]]:
        """Return all non-archived evidence (including low confidence) for full CSV export."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT e.*, s.workspace_id AS set_workspace_id
                FROM exam_freq_evidence e
                JOIN exam_paper_sets s ON s.set_id = e.set_id
                WHERE e.set_id = ?
                  AND e.is_archived = 0
                ORDER BY e.exam_year DESC, e.filename ASC, e.page_1based ASC, e.question_no ASC
                """,
                (str(set_id),),
            ).fetchall()
        return [self._row_to_evidence_dict(r) for r in rows]

    def get_ocr_page_set(self, set_id: str) -> set[tuple[str, int]]:
        """Return ``(material_id, page_1based)`` pairs flagged ``needs_ocr`` in checkpoints."""
        pages = self.get_ocr_needed_pages_for_set(set_id)
        return {
            (str(p.get("material_id") or ""), int(p.get("page_1based") or 0))
            for p in pages
        }

    def count_inferred_default_evidence(self, set_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT 1 FROM exam_freq_evidence
                WHERE set_id = ? AND is_archived = 0 AND points_source = 'inferred_default'
                LIMIT 1
                """,
                (str(set_id),),
            ).fetchone()
            return row is not None

    def save_roi_snapshot(
        self,
        *,
        subject_id: str,
        iso_week: str,
        days_to_exam: int | None,
        q1_goldmine_count: int,
        q2_guard_count: int,
        q3_defer_count: int,
        q4_ballast_count: int,
        weighted_readiness: float,
        top_improved_kcs: list[str] | None = None,
        user_id: str | None = None,
        workspace_id: str | None = None,
    ) -> str:
        uid, ws = resolve_scope_keys(user_id, workspace_id)
        now = time.time()
        snap_id = f"ers_{uuid.uuid4().hex[:12]}"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO exam_roi_snapshots (
                    snapshot_id, user_id, workspace_id, subject_id, iso_week,
                    days_to_exam, q1_goldmine_count, q2_guard_count, q3_defer_count,
                    q4_ballast_count, weighted_readiness, top_improved_kcs, captured_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, workspace_id, subject_id, iso_week) DO UPDATE SET
                    days_to_exam = excluded.days_to_exam,
                    q1_goldmine_count = excluded.q1_goldmine_count,
                    q2_guard_count = excluded.q2_guard_count,
                    q3_defer_count = excluded.q3_defer_count,
                    q4_ballast_count = excluded.q4_ballast_count,
                    weighted_readiness = excluded.weighted_readiness,
                    top_improved_kcs = excluded.top_improved_kcs,
                    captured_at = excluded.captured_at
                """,
                (
                    snap_id,
                    uid,
                    ws,
                    str(subject_id),
                    str(iso_week),
                    days_to_exam,
                    int(q1_goldmine_count),
                    int(q2_guard_count),
                    int(q3_defer_count),
                    int(q4_ballast_count),
                    float(weighted_readiness),
                    json.dumps(top_improved_kcs or []),
                    now,
                ),
            )
        return snap_id

    @staticmethod
    def _row_to_evidence_dict(row: sqlite3.Row) -> dict[str, Any]:
        bbox_norm = None
        if row["bbox_norm_json"]:
            try:
                parsed_bbox = json.loads(row["bbox_norm_json"])
                if isinstance(parsed_bbox, list) and len(parsed_bbox) == 4:
                    bbox_norm = [float(v) for v in parsed_bbox]
            except Exception:
                bbox_norm = None
        try:
            cont_pages = [int(p) for p in json.loads(row["continuation_pages"] or "[]")]
        except Exception:
            cont_pages = []
        try:
            sec_kcs = [str(k) for k in json.loads(row["secondary_kc_ids"] or "[]")]
        except Exception:
            sec_kcs = []
        ws_id = str(row["set_workspace_id"] if "set_workspace_id" in row.keys() else "default") or "default"
        ev_id = str(row["evidence_id"])
        doc_id = str(row["source_doc_id"])
        page_1based = int(row["page_1based"])
        quote = str(row["quote_snippet"] or "")
        return {
            "evidence_id": ev_id,
            "set_id": str(row["set_id"]),
            "source_doc_id": doc_id,
            "filename": str(row["filename"]),
            "exam_year": int(row["exam_year"]),
            "question_no": str(row["question_no"]),
            "question_type": str(row["question_type"]),
            "page_1based": page_1based,
            "continuation_pages": cont_pages,
            "bbox_norm": bbox_norm,
            "quote_snippet": quote,
            "points": float(row["points"]),
            "points_source": str(row["points_source"]),
            "mapped_kc_id": row["mapped_kc_id"],
            "secondary_kc_ids": sec_kcs,
            "mapping_confidence": float(row["mapping_confidence"]),
            "confidence_tier": str(row["confidence_tier"]),
            "mapping_source": str(row["mapping_source"]),
            "verified_by_user": bool(int(row["verified_by_user"] or 0)),
            "is_archived": bool(int(row["is_archived"] or 0)),
            "created_at": float(row["created_at"]),
            "updated_at": float(row["updated_at"]),
            "pdf_anchor": build_exam_evidence_pdf_anchor(
                evidence_id=ev_id,
                material_id=doc_id,
                page_1based=page_1based,
                bbox_norm=bbox_norm,
                quote=quote,
                content_workspace_id=ws_id,
                reading_workspace_id=None,
            ),
        }


def read_cross_db_rows(db_path: Path, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    """Read-only cross-DB query via store_registry.read_database(path) (no mode= kwarg)."""
    if not db_path.is_file():
        return []
    with read_database(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]
