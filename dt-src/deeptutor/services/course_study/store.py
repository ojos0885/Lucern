"""An additive, versioned study ledger, scoped at request time.

The course index owns the course. This store owns links, not uploaded files.
Records have independent revisions so a note cannot invalidate a draft answer.
"""

from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
import json
import sqlite3
import time
from typing import Any, Iterator, TypeVar
import uuid

from pydantic import BaseModel

from deeptutor.multi_user.learning_access import assert_learning_surface
from deeptutor.reading.store import ReadingStore
from deeptutor.services.cognition.identity import scope_keys
from deeptutor.services.courses import CourseNotFoundError, CourseService, get_course_service
from deeptutor.services.settings.interface_settings import get_guidance_policy
from deeptutor.services.storage.sqlite_conn import open_sqlite

from .models import StudySettings

T = TypeVar("T", bound=BaseModel)


class StudyError(Exception):
    """Stable non-sensitive failure reason for translated clients."""

    def __init__(self, code: str, status: int = 422):
        self.code = code
        self.status = status
        super().__init__(code)


def uid(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


def digest(value: Any) -> str:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    wire = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(wire.encode("utf-8")).hexdigest()


def check_version(expected: int, actual: int) -> None:
    if expected != actual:
        raise StudyError("version_conflict", 409)


def is_locked() -> bool:
    return bool(get_guidance_policy()["strict_lock_enabled"])


class StudyStore:
    def __init__(
        self,
        course_id: str,
        *,
        courses: CourseService | None = None,
        reader: ReadingStore | None = None,
    ):
        assert_learning_surface("reading")
        self.courses = courses or get_course_service()
        self.course_id = course_id
        self.scope = (*scope_keys(None, None), self.course.id)
        self.reader = reader or ReadingStore()
        self.path = self.courses.root / "study-v1.sqlite3"

    @property
    def course(self):
        try:
            return self.courses.get(self.course_id)
        except CourseNotFoundError as exc:
            raise StudyError("course_not_found", 404) from exc

    @contextmanager
    def transaction(self, *, write: bool = False) -> Iterator[StudyRecords]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open_sqlite(self.path, row_factory=sqlite3.Row) as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS study_records (
                owner TEXT NOT NULL, workspace TEXT NOT NULL, course TEXT NOT NULL,
                kind TEXT NOT NULL, id TEXT NOT NULL, version INTEGER NOT NULL,
                modified REAL NOT NULL, payload TEXT NOT NULL,
                PRIMARY KEY(owner, workspace, course, kind, id))"""
            )
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            if self.scope != (*scope_keys(None, None), self.course.id):
                raise StudyError("scope_changed", 403)
            yield StudyRecords(db, self.scope)


class StudyRecords:
    """All queries, including retries, include the full owner/workspace/course key."""

    def __init__(self, db: sqlite3.Connection, scope: tuple[str, str, str]):
        self.db = db
        self.scope = scope

    def row(self, kind: str, key: str = "current") -> sqlite3.Row | None:
        return self.db.execute(
            "SELECT payload, version, modified FROM study_records "
            "WHERE owner=? AND workspace=? AND course=? AND kind=? AND id=?",
            (*self.scope, kind, key),
        ).fetchone()

    def get(self, kind: str, model: type[T], key: str = "current") -> T | None:
        row = self.row(kind, key)
        return model.model_validate_json(row["payload"]) if row else None

    def require(self, kind: str, model: type[T], key: str) -> T:
        entry = self.get(kind, model, key)
        if entry is None:
            raise StudyError("record_not_found", 404)
        return entry

    def items(self, kind: str, model: type[T], *, limit: int = -1) -> Iterator[T]:
        rows = self.db.execute(
            "SELECT payload FROM study_records WHERE owner=? AND workspace=? AND course=? AND kind=? "
            "ORDER BY modified DESC, id LIMIT ?",
            (*self.scope, kind, limit),
        )
        for row in rows:
            yield model.model_validate_json(row["payload"])

    def put(self, kind: str, value: BaseModel, key: str = "current") -> None:
        self._write(kind, key, value.model_dump_json())

    def _write(self, kind: str, key: str, payload: str) -> None:
        self.db.execute(
            "INSERT INTO study_records(owner,workspace,course,kind,id,version,modified,payload) "
            "VALUES (?,?,?,?,?,1,?,?) ON CONFLICT(owner,workspace,course,kind,id) DO UPDATE SET "
            "version=version+1, modified=excluded.modified, payload=excluded.payload",
            (*self.scope, kind, key, time.time(), payload),
        )

    def settings(self) -> tuple[int, StudySettings]:
        row = self.row("settings")
        if not row:
            return 0, StudySettings()
        return row["version"], StudySettings.model_validate_json(row["payload"])

    def receipt(self, operation: str, request: BaseModel, request_id: str) -> str | None:
        row = self.row("receipt." + operation, request_id)
        if row is None:
            return None
        data = json.loads(row["payload"])
        if data["digest"] != digest(request):
            raise StudyError("request_conflict", 409)
        return data["result"]

    def record(
        self, operation: str, request: BaseModel, request_id: str, result: str = "current"
    ) -> None:
        # Only a pointer and a fingerprint. Never replay an old response without
        # re-checking the caller's current access to each referenced source.
        payload = json.dumps({"digest": digest(request), "result": result})
        self._write("receipt." + operation, request_id, payload)
