"""SQLite-backed unified chat session store package (R81 Batch 5 modular facade)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from deeptutor.services.path_service import get_path_service

from .categories import SQLiteCategoriesMixin
from .common import (
    ACTIVE_TURN_STATUSES,
    ALL_TURN_STATUSES,
    SCORE_TRENDS,
    TERMINAL_TURN_STATUSES,
    QuestionBankQuery,
    TurnRecord,
    _GRADED_RESULT_SQL,
    _GRADED_RESULT_SQL_UNALIASED,
    _ID_SAFE,
    _IMPORTED_ID_PREFIX,
    _NOT_RECYCLED_ENTRY_SQL,
    _PARENT_AUTO,
    _Unset,
    _escape_like,
    _json_dumps,
    _json_loads,
    _migration_lock,
    _trace_bounds,
    make_imported_session_id,
)
from .connection import SQLiteConnectionMixin
from .messages import SQLiteMessagesMixin
from .notebook import SQLiteNotebookMixin
from .question_bank import SQLiteQuestionBankMixin
from .schema import SQLiteSchemaMixin
from .sessions import SQLiteSessionsMixin
from .turns import SQLiteTurnsMixin


class SQLiteSessionStore(
    SQLiteConnectionMixin,
    SQLiteSchemaMixin,
    SQLiteSessionsMixin,
    SQLiteTurnsMixin,
    SQLiteMessagesMixin,
    SQLiteNotebookMixin,
    SQLiteQuestionBankMixin,
    SQLiteCategoriesMixin,
):
    """Persist unified chat sessions, turns, messages, and question-bank entries in SQLite."""


_instances: dict[str, SQLiteSessionStore] = {}


def get_sqlite_session_store() -> SQLiteSessionStore:
    db_path = get_path_service().get_chat_history_db().resolve()
    key = str(db_path)
    if key not in _instances:
        _instances[key] = SQLiteSessionStore(db_path=db_path)
    from deeptutor.modules.catalog import module_enabled

    if not module_enabled("mastery"):
        return _instances[key]
    from deeptutor.multi_user.context import current_account_id
    from deeptutor.services.cognition.migration import migrate_current_workspace_once
    from deeptutor.services.workspace.context import current_workspace_id

    try:
        user = current_account_id()
    except PermissionError:
        # Background startup can open the store before an authenticated request exists.
        return _instances[key]
    migrate_current_workspace_once(
        _instances[key], user_id=user, workspace_id=current_workspace_id() or "default"
    )
    return _instances[key]


def get_sqlite_session_store_for(path_service: Any) -> SQLiteSessionStore:
    """Store for an explicit path service (a scope other than the current one).

    Partner turns run inside the partner's synthetic scope but record question
    bank entries into the learner-facing bank; the target scope's path service
    resolves its chat-history db, and instances stay cached per resolved path.
    """
    db_path = path_service.get_chat_history_db().resolve()
    key = str(db_path)
    if key not in _instances:
        _instances[key] = SQLiteSessionStore(db_path=db_path)
    return _instances[key]


__all__ = [
    "ACTIVE_TURN_STATUSES",
    "ALL_TURN_STATUSES",
    "QuestionBankQuery",
    "SCORE_TRENDS",
    "SQLiteSessionStore",
    "TERMINAL_TURN_STATUSES",
    "TurnRecord",
    "get_sqlite_session_store",
    "get_sqlite_session_store_for",
    "make_imported_session_id",
]
