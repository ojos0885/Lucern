"""Sandboxed shell execution: pluggable isolation backends + per-user quota."""

from importlib import import_module as _load_public_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from deeptutor.services.sandbox.service import (
        SandboxService,
        exec_capability_available,
        get_sandbox_service,
        reset_sandbox_service,
    )

from deeptutor.services.sandbox.spec import (
    ExecRequest,
    ExecResult,
    IsolationLevel,
    Mount,
    ResourceLimits,
)

__all__ = [
    "ExecRequest",
    "ExecResult",
    "IsolationLevel",
    "Mount",
    "ResourceLimits",
    "SandboxService",
    "exec_capability_available",
    "get_sandbox_service",
    "reset_sandbox_service",
]

_LAZY_EXPORTS = {
    "SandboxService": "deeptutor.services.sandbox.service",
    "exec_capability_available": "deeptutor.services.sandbox.service",
    "get_sandbox_service": "deeptutor.services.sandbox.service",
    "reset_sandbox_service": "deeptutor.services.sandbox.service",
}


def __getattr__(name: str):
    if module_name := _LAZY_EXPORTS.get(name):
        value = getattr(_load_public_module(module_name, __name__), name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
