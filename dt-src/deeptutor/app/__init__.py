"""Public application facades for CLI, Web, and SDK adapters."""

from importlib import import_module as _load_public_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .container import ApplicationContainer, get_application_container
    from .engine import TurnEngine, get_turn_engine
    from .facade import CapabilityAvailability, DeepTutorApp, TurnRequest
    from .service import TurnApplicationService


__all__ = [
    "ApplicationContainer",
    "CapabilityAvailability",
    "DeepTutorApp",
    "TurnApplicationService",
    "TurnEngine",
    "TurnRequest",
    "get_application_container",
    "get_turn_engine",
]

_LAZY_EXPORTS = {
    "ApplicationContainer": ".container",
    "CapabilityAvailability": ".facade",
    "DeepTutorApp": ".facade",
    "TurnApplicationService": ".service",
    "TurnEngine": ".engine",
    "TurnRequest": ".facade",
    "get_application_container": ".container",
    "get_turn_engine": ".engine",
}


def __getattr__(name: str):
    if module_name := _LAZY_EXPORTS.get(name):
        value = getattr(_load_public_module(module_name, __name__), name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
