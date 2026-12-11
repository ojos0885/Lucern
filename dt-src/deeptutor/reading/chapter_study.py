"""Scoped chapter goals and an append-only learner journal; never a mastery score."""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from deeptutor.reading.catalog_store import ReadingCatalogStore
from deeptutor.reading.models import MaterialNotFound, ReadingUpgradeConflict


def chapter_study_id(workspace_id: str, session_id: str, material_id: str,
                     material_revision: int, page_from: int, page_to: int) -> str:
    scope = [workspace_id, session_id, material_id, material_revision, page_from, page_to]
    return "study_" + hashlib.sha256(json.dumps(scope).encode()).hexdigest()[:40]


class ChapterGoal(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=300)
    self_checked: bool = False


class ChapterCheckpoint(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    workspace_id: str = Field(min_length=1, max_length=128)
    session_id: str = Field(min_length=1, max_length=128)
    material_id: str = Field(min_length=1, max_length=128)
    material_revision: int = Field(ge=1)
    page_from: int = Field(ge=1)
    page_to: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=200)
    goals: list[ChapterGoal] = Field(min_length=1, max_length=8)
    next_focus: str = Field(default="", max_length=600)
    note: str = Field(default="", max_length=2000)
    resume_locator: int = Field(ge=1)
    expected_version: int = Field(ge=0)
    request_id: str = Field(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")

    @model_validator(mode="after")
    def valid_span(self) -> ChapterCheckpoint:
        if not self.page_from <= self.resume_locator <= self.page_to:
            raise ValueError("Resume location must be inside the chapter range")
        if len({goal.text for goal in self.goals}) != len(self.goals):
            raise ValueError("Chapter goals must be distinct")
        return self

    @property
    def study_id(self) -> str:
        return chapter_study_id(self.workspace_id, self.session_id, self.material_id,
                                self.material_revision, self.page_from, self.page_to)


class ChapterStudyStore(ReadingCatalogStore):
    """Additive tables in the existing private reading catalog and its backups."""

    def __init__(self, root=None) -> None:
        super().__init__(root)
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS reading_chapter_studies (
                    study_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL REFERENCES reading_workspaces(workspace_id) ON DELETE CASCADE,
                    session_id TEXT NOT NULL REFERENCES reading_workspace_sessions(session_id) ON DELETE CASCADE,
                    material_id TEXT NOT NULL REFERENCES reading_materials(material_id) ON DELETE CASCADE,
                    version INTEGER NOT NULL,
                    updated_at REAL NOT NULL,
                    snapshot TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_chapter_studies_updated
                    ON reading_chapter_studies(updated_at DESC);
                CREATE TABLE IF NOT EXISTS reading_chapter_entries (
                    study_id TEXT NOT NULL REFERENCES reading_chapter_studies(study_id) ON DELETE CASCADE,
                    request_id TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    snapshot TEXT NOT NULL,
                    PRIMARY KEY(study_id, request_id),
                    UNIQUE(study_id, version)
                );
            """)

    def get_study(self, study_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute("SELECT snapshot FROM reading_chapter_studies WHERE study_id=?", (study_id,)).fetchone()
        if row is None:
            raise MaterialNotFound("Chapter study not found")
        return json.loads(row["snapshot"])

    def list_studies(self, session_id: str = "", limit: int = 30) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT snapshot FROM reading_chapter_studies WHERE (?='' OR session_id=?) ORDER BY updated_at DESC LIMIT ?",
                (session_id, session_id, limit),
            ).fetchall()
        return [json.loads(row["snapshot"]) for row in rows]

    def entries(self, study_id: str, before_version: int = 2147483647) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT snapshot FROM reading_chapter_entries WHERE study_id=? AND version<? ORDER BY version DESC LIMIT 30",
                (study_id, before_version),
            ).fetchall()
        return [json.loads(row["snapshot"]) for row in rows]

    def checkpoint(self, value: ChapterCheckpoint) -> dict[str, Any]:
        payload = value.model_dump()
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        study_id = value.study_id
        with self._connect() as conn:
            # A write lock makes compare-and-swap effective across processes too.
            conn.execute("BEGIN IMMEDIATE")
            prior = conn.execute(
                "SELECT * FROM reading_chapter_entries WHERE study_id=? AND request_id=?", (study_id, value.request_id),
            ).fetchone()
            if prior:
                if prior["request_hash"] != digest:
                    raise ReadingUpgradeConflict("Request id already used for a different checkpoint")
                return json.loads(prior["snapshot"])
            current = conn.execute("SELECT version FROM reading_chapter_studies WHERE study_id=?", (study_id,)).fetchone()
            version = int(current["version"]) if current else 0
            if value.expected_version != version:
                raise ReadingUpgradeConflict("Chapter changed in another window. Reload before saving.")
            # Recheck membership under the same transaction as the write.
            member = conn.execute("""SELECT 1 FROM reading_workspace_sessions s
                JOIN reading_workspace_materials m ON m.workspace_id=s.workspace_id
                WHERE s.session_id=? AND s.workspace_id=? AND m.material_id=?""",
                (value.session_id, value.workspace_id, value.material_id)).fetchone()
            if not member:
                raise MaterialNotFound("Chapter session or material no longer belongs to this collection")
            snapshot = {k: v for k, v in payload.items() if k not in {"expected_version", "request_id"}}
            snapshot.update(study_id=study_id, version=version + 1, updated_at=time.time(), progress_source="learner_self_check")
            encoded = json.dumps(snapshot, ensure_ascii=False)
            conn.execute("""INSERT INTO reading_chapter_studies VALUES(?,?,?,?,?,?,?)
                ON CONFLICT(study_id) DO UPDATE SET version=excluded.version, updated_at=excluded.updated_at, snapshot=excluded.snapshot""",
                (study_id, value.workspace_id, value.session_id, value.material_id, version + 1, snapshot["updated_at"], encoded))
            conn.execute("INSERT INTO reading_chapter_entries VALUES(?,?,?,?,?)",
                         (study_id, value.request_id, digest, version + 1, encoded))
        return snapshot
