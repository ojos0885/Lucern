"""Shared constants, dataclasses, and pure helpers for SQLiteSessionStore."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any
import uuid

from deeptutor.core.assessment import (
    ASSESSMENT_RESULTS,
    ASSESSMENT_SOURCES,
    ASSESSMENT_TYPES,
)

from ..migration_lock import exclusive_lock


def _json_dumps(value: Any) -> str:
    # default=str: a single non-serializable object inside an event payload
    # (e.g. a dataclass smuggled into tool args) must degrade to its repr,
    # never kill message/event persistence for the whole turn.
    return json.dumps(value, ensure_ascii=False, default=str)


def _escape_like(value: str) -> str:
    """Escape LIKE wildcards so a search term matches itself literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@contextmanager
def _migration_lock(db_path: Path) -> Iterator[None]:
    """Serialize idempotent schema upgrades across worker processes."""
    lock_path = db_path.with_name(f"{db_path.name}.migrate.lock")
    with exclusive_lock(lock_path):
        yield


# Sentinel so ``add_message`` can distinguish "caller wants the legacy
# auto-pick-latest-message default" from "caller explicitly wants the
# message attached at the session root (parent = NULL)". Both surface as
# ``None`` in the public ``parent_message_id`` arg, which is why we need
# a sentinel separate from None.
class _Unset:
    pass


_PARENT_AUTO = _Unset()


def _trace_bounds(started_at: Any, ended_at: Any) -> dict[str, float]:
    """The turn's real wall-clock span, for a preview that cannot carry it.

    Omitted entirely when either bound is missing, so a consumer can tell
    "this turn has no recorded span" from "this turn took zero seconds".
    """
    try:
        start = float(started_at)
        end = float(ended_at)
    except (TypeError, ValueError):
        return {}
    return {"started_at": start, "ended_at": max(start, end)}


def _json_loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return default


# Imported conversations share the session tables with native chats but carry
# this id prefix as their discriminator (see ``SQLiteSessionStore._WHERE_*``).
_IMPORTED_ID_PREFIX = "imported_"
_ID_SAFE = re.compile(r"[^A-Za-z0-9_-]")
SCORE_TRENDS = frozenset({"new", "improved", "declined", "unchanged"})
# Stored ``result=''`` is a pre-v2 row: treat it as already graded so wrong
# lists do not swallow ungraded spectacle rows, and old incorrect rows stay
# in the wrong filter.
_GRADED_RESULT_SQL = "COALESCE(NULLIF(n.result,''),'graded') NOT IN ('ungraded','voided','')"
_GRADED_RESULT_SQL_UNALIASED = (
    "COALESCE(NULLIF(result,''),'graded') NOT IN ('ungraded','voided','')"
)
# An entry whose session sits in the recycle bin is hidden from the question
# bank until the session is restored. ``{entries}`` names the notebook_entries
# alias of the surrounding query, so every listing, count and chip applies the
# same rule.
_NOT_RECYCLED_ENTRY_SQL = (
    "NOT EXISTS (SELECT 1 FROM sessions s"
    " WHERE s.id = {entries}.session_id AND s.deleted_at IS NOT NULL)"
)
ACTIVE_TURN_STATUSES = frozenset({"queued", "running", "waiting_input"})
TERMINAL_TURN_STATUSES = frozenset({"completed", "failed", "cancelled"})
ALL_TURN_STATUSES = ACTIVE_TURN_STATUSES | TERMINAL_TURN_STATUSES


def make_imported_session_id(source: str, external_id: str) -> str:
    """Build a deterministic, dedup-friendly id for an imported conversation.

    ``source`` (e.g. ``claude_code``/``codex``) namespaces the original
    session uuid so two tools that happen to reuse an id never collide; the
    determinism is what makes re-importing the same folder idempotent.
    """
    src = _ID_SAFE.sub("-", (source or "external").strip()) or "external"
    ext = _ID_SAFE.sub("-", (external_id or "").strip()) or uuid.uuid4().hex
    return f"{_IMPORTED_ID_PREFIX}{src}_{ext}"


@dataclass
class TurnRecord:
    id: str
    session_id: str
    capability: str
    status: str
    error: str
    created_at: float
    updated_at: float
    finished_at: float | None
    last_seq: int = 0
    owner_id: str = ""
    fencing_token: int = 0
    state_version: int = 1
    failure_code: str = ""
    retryable: bool = False
    assistant_message_id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "turn_id": self.id,
            "session_id": self.session_id,
            "capability": self.capability,
            "status": self.status,
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "finished_at": self.finished_at,
            "last_seq": self.last_seq,
            "owner_id": self.owner_id,
            "fencing_token": self.fencing_token,
            "state_version": self.state_version,
            "failure_code": self.failure_code,
            "retryable": self.retryable,
            "assistant_message_id": self.assistant_message_id,
        }


@dataclass(frozen=True)
class QuestionBankQuery:
    """One question-bank listing request.

    A value object instead of a widening positional signature: the store's
    ``_run`` helper only forwards positional args, so every new filter used
    to mean another parameter threaded through three layers. Callers build
    a query, the store reads it — adding a filter never changes an arity.

    ``category_id`` and ``uncategorized`` are mutually exclusive views of the
    same axis; when both are supplied the explicit category wins, because a
    caller asking for one category always means "show me that category".
    """

    category_id: int | None = None
    uncategorized: bool = False
    mistakes_only: bool = False
    bookmarked: bool | None = None
    is_correct: bool | None = None
    source: str = ""
    material_id: str = ""
    section_id: str = ""
    assessment_type: str = ""
    result: str = ""
    mastery_path_id: str = ""
    knowledge_point_id: str = ""
    grade_band: str = ""
    subject_id: str = ""
    module_id: str = ""
    resolved: bool | None = None
    score_trend: str = ""
    search: str = ""
    session_id: str | None = None
    session_ids: Sequence[str] | None = None
    allowed_material_ids: Sequence[str] | None = None
    sort: str = "recent"
    limit: int = 50
    offset: int = 0

    def normalized(self) -> "QuestionBankQuery":
        """Clamp untrusted inputs into the ranges the SQL below assumes."""
        def _u(v: Any) -> Any:
            return v.default if not isinstance(v, (str, bool, int, float, type(None))) and hasattr(v, "default") else v

        def _s(v: Any) -> str:
            return str(_u(v) or "").strip()

        category_id = _u(self.category_id)
        uncategorized = bool(_u(self.uncategorized))
        source = _s(self.source)
        assessment_type = _s(self.assessment_type)
        result = _s(self.result)
        score_trend = _s(self.score_trend)
        sort = _u(self.sort)
        limit = int(_u(self.limit))
        offset = int(_u(self.offset))
        return QuestionBankQuery(
            category_id=category_id,
            mistakes_only=bool(_u(self.mistakes_only)),
            uncategorized=uncategorized and category_id is None,
            bookmarked=_u(self.bookmarked),
            is_correct=_u(self.is_correct),
            source=source if source in ASSESSMENT_SOURCES else "",
            material_id=_s(self.material_id),
            section_id=_s(self.section_id),
            assessment_type=assessment_type if assessment_type in ASSESSMENT_TYPES else "",
            result=result if result in ASSESSMENT_RESULTS else "",
            mastery_path_id=_s(self.mastery_path_id),
            knowledge_point_id=_s(self.knowledge_point_id),
            grade_band=_s(self.grade_band)[:32],
            subject_id=_s(self.subject_id)[:128],
            module_id=_s(self.module_id)[:128],
            resolved=_u(self.resolved),
            score_trend=score_trend if score_trend in SCORE_TRENDS else "",
            search=_s(self.search)[:200],
            session_id=_u(self.session_id),
            session_ids=None if self.session_ids is None else tuple(self.session_ids),
            allowed_material_ids=None
            if self.allowed_material_ids is None
            else tuple(
                sorted({str(m).strip() for m in self.allowed_material_ids if str(m).strip()})
            ),
            sort="oldest" if sort == "oldest" else "recent",
            limit=max(1, min(limit, 500)),
            offset=max(0, offset),
        )
