"""Persist the device route separately from retired subscription profiles."""

from __future__ import annotations

import json
from pathlib import Path
import secrets

from deeptutor.services.file_io import atomic_write_json, read_text
from deeptutor.services.model_network import ModelNetworkError, normalize_model_network

MODES = frozenset({"inherit", "direct", "local_proxy", "smart_domestic_direct"})


class GatewayError(ValueError):
    """An invalid or unavailable application network route."""


def gateway_error_message(exc: GatewayError) -> str:
    """Return an actionable message for user-facing API and UI error boundaries."""
    code = str(exc).strip()
    if code == "invalid_local_proxy_url":
        return (
            "Application network route needs setup: open Settings → Network to choose "
            "Keep existing connection, Direct connection, or a local HTTP proxy URL "
            "(or set this provider's Model Connection)."
        )
    if code == "configuration_unreadable":
        return (
            "Application network route configuration is unreadable. "
            "Open Settings → Network and save a route again."
        )
    return (
        f"Application network route error ({code}). "
        "Check Settings → Network or this provider's Model Connection."
    )


def local_proxy(value: str) -> str:
    try:
        return normalize_model_network({"mode": "proxy", "proxy_url": value})["proxy_url"]
    except ModelNetworkError:
        raise GatewayError("invalid_local_proxy_url") from None


class GatewayStore:
    def __init__(self, root: Path):
        self.root = root
        self.path = root / "route.json"

    def load(self) -> dict:
        source = self.path if self.path.exists() else self.root / "gateway.json"
        try:
            data = json.loads(read_text(source))
        except FileNotFoundError:
            data = {}
        except (OSError, ValueError):
            raise GatewayError("configuration_unreadable") from None
        if not isinstance(data, dict):
            raise GatewayError("configuration_unreadable")
        mode = data.get("mode", "inherit")
        address = data.get("local_proxy_url", "")
        onboarding = data.get("onboarding", "pending")
        if source != self.path and mode == "managed":
            # A new proxy must be explicitly chosen for a previously pinned route.
            mode, address, onboarding = "local_proxy", "", "pending"
        if mode not in MODES or not isinstance(address, str):
            raise GatewayError("configuration_unreadable")
        return {
            "mode": mode,
            "local_proxy_url": local_proxy(address) if address else "",
            "smart_domestic_direct": mode == "smart_domestic_direct"
            or data.get("smart_domestic_direct", True) is True,
            "onboarding": onboarding,
            "revision": str(data.get("revision", "0")),
        }

    def save(self, state: dict) -> dict:
        saved = {**state, "revision": secrets.token_hex(8)}
        atomic_write_json(self.path, saved)
        return saved
