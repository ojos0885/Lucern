from .memory import MemoryCoordinator
from .protocol import RuntimeCoordinator
from .recovery import TurnRecoveryService
from .settings import (
    CoordinationSettings,
    RuntimeConfigurationError,
    create_runtime_coordinator,
)
from .types import (
    LeaderLease,
    TurnCommand,
    TurnCommandKind,
    TurnFailureCode,
    TurnLease,
    TurnStatus,
)

__all__ = [
    "LeaderLease",
    "CoordinationUnavailableError",
    "CoordinationSettings",
    "MemoryCoordinator",
    "RuntimeCoordinator",
    "RuntimeConfigurationError",
    "RedisCoordinator",
    "TurnCommand",
    "TurnCommandKind",
    "TurnFailureCode",
    "TurnLease",
    "TurnRecoveryService",
    "TurnStatus",
    "create_runtime_coordinator",
]


def __getattr__(name):
    if name in {"CoordinationUnavailableError", "RedisCoordinator"}:
        from . import redis

        return getattr(redis, name)
    raise AttributeError(name)
