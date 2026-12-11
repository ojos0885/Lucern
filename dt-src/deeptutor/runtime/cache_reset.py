"""Shared cache reset after selecting a runtime home.

Service imports remain lazy so CLI/bootstrap can select DEEPTUTOR_HOME first.
"""

from __future__ import annotations


def reset_runtime_singletons() -> None:
    """Refresh home-dependent caches after selecting an installation."""
    from deeptutor.services.storage.store_registry import SQLiteStoreRegistry

    SQLiteStoreRegistry.reset_all()
