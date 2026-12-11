"""Unified repository-backed session management."""

from importlib import import_module as _load_public_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .turn_runtime import TurnRuntimeManager, get_turn_runtime_manager

from .protocol import SessionStoreProtocol
from .sqlite_store import (
    SQLiteSessionStore,
    get_sqlite_session_store,
    get_sqlite_session_store_for,
    make_imported_session_id,
)


def get_session_store() -> SessionStoreProtocol:
    """Return the SQLite repository for the authenticated workspace."""
    return get_sqlite_session_store()


__all__ = [
    "SessionStoreProtocol",
    "SQLiteSessionStore",
    "TurnRuntimeManager",
    "get_session_store",
    "get_sqlite_session_store",
    "get_sqlite_session_store_for",
    "get_turn_runtime_manager",
    "make_imported_session_id",
]

_LAZY_EXPORTS = {
    "TurnRuntimeManager": ".turn_runtime",
    "get_turn_runtime_manager": ".turn_runtime",
}


def __getattr__(name: str):
    if module_name := _LAZY_EXPORTS.get(name):
        value = getattr(_load_public_module(module_name, __name__), name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
