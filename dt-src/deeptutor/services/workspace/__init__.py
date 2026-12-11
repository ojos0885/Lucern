"""User-selected content workspace.

Durable private data (settings, databases, memory, knowledge bases, logs, and
presentation snapshots) remains owned by ``PathService``. Short-lived sandbox
state uses a protected ``.deeptutor`` directory below each turn output so the
isolated sidecar can access it; workspace tools and artifact discovery hide it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .service import (
        ContentWorkspaceService,
        WorkspaceBinding,
        WorkspaceError,
        WorkspaceItem,
        get_content_workspace_service,
    )

__all__ = [
    "ContentWorkspaceService",
    "WorkspaceBinding",
    "WorkspaceError",
    "WorkspaceItem",
    "get_content_workspace_service",
]

_LAZY_EXPORTS = frozenset(__all__)


def __getattr__(name: str) -> Any:
    if name in _LAZY_EXPORTS:
        from . import service

        return getattr(service, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | _LAZY_EXPORTS)
