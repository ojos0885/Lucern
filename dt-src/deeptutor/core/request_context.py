"""Identity of a paired device attached to the current request or turn."""

from contextvars import ContextVar
from typing import Any

lan_companion_device: ContextVar[dict[str, Any] | None] = ContextVar(
    "deeptutor_lan_companion_device", default=None
)


def get_lan_companion_device() -> dict[str, Any] | None:
    return lan_companion_device.get()
