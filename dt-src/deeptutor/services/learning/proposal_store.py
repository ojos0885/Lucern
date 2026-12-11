"""Idempotent storage and transactional application for conversational learning proposals (R73 P1-1).

Provides an atomic SQLite-backed store so ``propose_study_plan`` and ``propose_mastery_course``
cards emitted during chat survive page reload, isolate per-user/per-workspace ownership, and
never create duplicate plans or mastery courses when the learner double-clicks "Apply".
"""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any, Literal

ProposalKind = Literal["study_plan", "mastery_course"]


def proposal_owner_and_workspace() -> tuple[str, str]:
    from deeptutor.multi_user.context import current_account_id
    from deeptutor.services.workspace.context import current_workspace_id

    return current_account_id(), current_workspace_id()


class ProposalNotFoundError(LookupError):
    """Raised when a proposal does not exist or belongs to another owner/workspace."""


class ProposalBusyError(RuntimeError):
    """Raised when a concurrent apply request is already committing the same proposal."""


class LearningProposalStore:
    """SQLite-backed idempotent store for chat-generated study plan & mastery course proposals."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=15000")
        return conn

    def _ensure_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS learning_proposals (
                    proposal_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    owner_id TEXT NOT NULL DEFAULT 'local',
                    workspace_id TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL,
                    summary TEXT NOT NULL DEFAULT '',
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    result_json TEXT,
                    created_at REAL NOT NULL,
                    applied_at REAL
                );
                CREATE INDEX IF NOT EXISTS idx_learning_proposals_scope
                    ON learning_proposals (owner_id, workspace_id, created_at DESC);
                """
            )

    def create_proposal(
        self,
        *,
        kind: ProposalKind,
        title: str,
        summary: str = "",
        payload: dict[str, Any],
        owner_id: str = "local",
        workspace_id: str = "",
        proposal_id: str | None = None,
    ) -> dict[str, Any]:
        pid = (proposal_id or f"prop_{uuid.uuid4().hex[:12]}").strip()
        clean_title = (title or "").strip()[:160] or ("学习计划" if kind == "study_plan" else "掌握路径")
        clean_summary = (summary or "").strip()[:600]
        now = time.time()
        stored_payload = dict(payload or {})
        stored_payload["proposal_id"] = pid
        stored_payload["kind"] = kind
        stored_payload["title"] = clean_title
        stored_payload["summary"] = clean_summary

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    """
                    INSERT INTO learning_proposals
                        (proposal_id, kind, owner_id, workspace_id, title, summary, payload_json, status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                    ON CONFLICT(proposal_id) DO NOTHING
                    """,
                    (
                        pid,
                        kind,
                        str(owner_id or "local"),
                        str(workspace_id or ""),
                        clean_title,
                        clean_summary,
                        json.dumps(stored_payload, ensure_ascii=False),
                        now,
                    ),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

        return self.get_proposal(pid, owner_id=owner_id, workspace_id=workspace_id)

    def get_proposal(
        self,
        proposal_id: str,
        *,
        owner_id: str = "local",
        workspace_id: str = "",
    ) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM learning_proposals
                WHERE proposal_id = ? AND owner_id = ? AND workspace_id = ?
                """,
                (proposal_id, str(owner_id or "local"), str(workspace_id or "")),
            ).fetchone()
        if row is None:
            raise ProposalNotFoundError(f"Proposal not found: {proposal_id}")
        payload = json.loads(row["payload_json"]) if row["payload_json"] else {}
        result = json.loads(row["result_json"]) if row["result_json"] else None
        return {
            "proposal_id": row["proposal_id"],
            "kind": row["kind"],
            "title": row["title"],
            "summary": row["summary"],
            "payload": payload,
            "status": row["status"],
            "result": result,
            "created_at": row["created_at"],
            "applied_at": row["applied_at"],
        }

    def apply_proposal(
        self,
        proposal_id: str,
        *,
        owner_id: str = "local",
        workspace_id: str = "",
    ) -> dict[str, Any]:
        """Atomically claim and apply a proposal; repeated calls return the original result."""
        owner = str(owner_id or "local")
        ws = str(workspace_id or "")
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    """
                    SELECT * FROM learning_proposals
                    WHERE proposal_id = ? AND owner_id = ? AND workspace_id = ?
                    """,
                    (proposal_id, owner, ws),
                ).fetchone()
                if row is None:
                    conn.execute("ROLLBACK")
                    raise ProposalNotFoundError(f"Proposal not found: {proposal_id}")
                status = str(row["status"] or "pending")
                if status == "applied":
                    cached = json.loads(row["result_json"]) if row["result_json"] else {}
                    conn.execute("COMMIT")
                    return {**cached, "ok": True, "already_applied": True, "proposal_id": proposal_id}
                if status == "applying":
                    started_at = float(row["applied_at"] or 0.0)
                    if started_at > 0 and (time.time() - started_at) < 45.0:
                        conn.execute("ROLLBACK")
                        raise ProposalBusyError("Proposal is currently being applied.")
                conn.execute(
                    "UPDATE learning_proposals SET status = 'applying', applied_at = ? WHERE proposal_id = ?",
                    (time.time(), proposal_id),
                )
                conn.execute("COMMIT")
            except Exception:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise

        payload = json.loads(row["payload_json"]) if row["payload_json"] else {}
        kind = str(row["kind"])
        title = str(row["title"])
        summary = str(row["summary"] or "")

        try:
            if kind == "mastery_course":
                applied_result = _materialize_mastery_course(title=title, summary=summary, payload=payload)
            else:
                applied_result = _materialize_study_plan(title=title, summary=summary, payload=payload)
        except Exception:
            with self._connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    "UPDATE learning_proposals SET status = 'pending' WHERE proposal_id = ? AND status = 'applying'",
                    (proposal_id,),
                )
                conn.execute("COMMIT")
            raise

        now = time.time()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    """
                    UPDATE learning_proposals
                    SET status = 'applied', result_json = ?, applied_at = ?
                    WHERE proposal_id = ?
                    """,
                    (json.dumps(applied_result, ensure_ascii=False), now, proposal_id),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

        return {**applied_result, "ok": True, "already_applied": False, "proposal_id": proposal_id}


def _materialize_mastery_course(*, title: str, summary: str, payload: dict[str, Any]) -> dict[str, Any]:
    from deeptutor.learning.models import (
        KnowledgePoint,
        KnowledgeType,
        LearningModule,
        TopicMetadata,
    )
    from deeptutor.learning.storage import LearningStore

    raw_modules = payload.get("modules") if isinstance(payload.get("modules"), list) else []
    built_modules: list[LearningModule] = []
    prev_kp_id = ""
    total_kps = 0
    for m_idx, raw_mod in enumerate(raw_modules[:12], start=1):
        if isinstance(raw_mod, dict):
            mod_name = str(
                raw_mod.get("name") or raw_mod.get("title") or f"Module {m_idx}"
            ).strip()[:100]
            raw_kps = (
                raw_mod.get("kps")
                or raw_mod.get("topics")
                or raw_mod.get("objectives")
                or raw_mod.get("knowledge_points")
                or []
            )
        else:
            mod_name = str(raw_mod).strip()[:100] or f"Module {m_idx}"
            raw_kps = [mod_name]
        module_id = f"mod_{m_idx}_{uuid.uuid4().hex[:6]}"
        kps: list[KnowledgePoint] = []
        for k_idx, kp_raw in enumerate(list(raw_kps)[:8], start=1):
            kp_title = (
                str(kp_raw.get("title") or kp_raw.get("name") or "").strip()
                if isinstance(kp_raw, dict)
                else str(kp_raw).strip()
            )[:120]
            if not kp_title:
                continue
            kp_id = f"kp_{m_idx}_{k_idx}_{uuid.uuid4().hex[:6]}"
            prereqs = [prev_kp_id] if prev_kp_id else []
            kps.append(
                KnowledgePoint(
                    id=kp_id,
                    name=kp_title,
                    module_id=module_id,
                    description=str(kp_raw.get("description") or "")[:300] if isinstance(kp_raw, dict) else "",
                    type=KnowledgeType.CONCEPT,
                    prerequisite_ids=prereqs,
                )
            )
            prev_kp_id = kp_id
            total_kps += 1
        if kps:
            built_modules.append(
                LearningModule(
                    id=module_id,
                    order=m_idx,
                    name=mod_name,
                    description="",
                    knowledge_points=kps,
                )
            )

    if not built_modules:
        kp_id = f"kp_1_1_{uuid.uuid4().hex[:6]}"
        module_id = f"mod_1_{uuid.uuid4().hex[:6]}"
        built_modules.append(
            LearningModule(
                id=module_id,
                order=1,
                name=title,
                description=summary,
                knowledge_points=[
                    KnowledgePoint(
                        id=kp_id,
                        name=title,
                        module_id=module_id,
                        description=summary,
                        type=KnowledgeType.CONCEPT,
                    )
                ],
            )
        )
        total_kps = 1

    path_id = f"path_{uuid.uuid4().hex[:10]}"
    store = LearningStore()
    with store.transaction(path_id, create=True) as tx:
        tx.progress.name = title
        tx.progress.modules = built_modules
        tx.put_topic(
            TopicMetadata(
                path_id=path_id, goal=str(payload.get("goal") or title)[:300], description=summary
            ),
            [],
        )
        tx.touch()
    from deeptutor.services.cognition.objectives import register_path_objectives

    register_path_objectives(path_id, built_modules)
    return {
        "kind": "mastery_course",
        "path_id": path_id,
        "created_id": path_id,
        "title": title,
        "module_count": len(built_modules),
        "kp_count": total_kps,
        "route": f"/learning/mastery/{path_id}",
    }


def _materialize_study_plan(*, title: str, summary: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Persist a structured study plan as a Mastery Path + Learning Journal mission."""
    steps = payload.get("steps") or payload.get("milestones") or payload.get("phases") or []
    modules_payload: list[dict[str, Any]] = []
    if isinstance(steps, list) and steps:
        for idx, step in enumerate(steps[:8], start=1):
            if isinstance(step, dict):
                name = str(step.get("title") or step.get("phase") or step.get("week") or f"阶段 {idx}").strip()
                tasks = step.get("tasks") or step.get("items") or []
                if isinstance(tasks, str):
                    tasks = [tasks]
                kps = [str(x).strip() for x in tasks if str(x).strip()] or [name]
                modules_payload.append({"name": name, "kps": kps[:6]})
            elif str(step).strip():
                modules_payload.append({"name": f"阶段 {idx}", "kps": [str(step).strip()]})

    course_result = _materialize_mastery_course(
        title=title,
        summary=summary,
        payload={
            "modules": modules_payload,
            "goal": str(payload.get("goal") or summary or title),
            "level": str(payload.get("target_date") or payload.get("duration") or ""),
        },
    )

    try:
        from deeptutor.services.learning_journal import get_learning_journal_store

        jstore = get_learning_journal_store()
        jstore.set_mission(
            topic=title,
            why=str(payload.get("goal") or summary or "")[:240],
            level=str(payload.get("duration") or payload.get("level") or "")[:80],
        )
    except Exception:
        pass

    return {
        **course_result,
        "kind": "study_plan",
    }


def get_proposal_store() -> LearningProposalStore:
    from deeptutor.services.session.sqlite_store import get_sqlite_session_store

    return LearningProposalStore(get_sqlite_session_store().db_path)
