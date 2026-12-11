"""Runtime-layer network host helpers shared by CLI, launcher, and API adapters.

Keeping these pure stdlib helpers under ``deeptutor.runtime`` prevents runtime
launchers from depending upward on FastAPI adapter modules.
"""

from __future__ import annotations

import ipaddress
import os
from pathlib import Path
from urllib.parse import urlsplit


def is_running_in_container() -> bool:
    """Return True when running inside a Docker/Podman/OCI container."""
    env_flag = os.environ.get("DEEPTUTOR_IN_DOCKER", "").strip().lower()
    if env_flag in {"1", "true", "yes", "on"}:
        return True
    if env_flag in {"0", "false", "no", "off"}:
        return False
    return Path("/.dockerenv").exists() or Path("/run/.containerenv").exists()


def resolve_default_bind_host(
    explicit_host: str | None = None,
    *,
    lan: bool = False,
) -> str:
    """Resolve the default listen host safely for bare-metal vs containers."""
    if explicit_host and explicit_host.strip():
        return explicit_host.strip()
    if lan:
        return "0.0.0.0"
    for env_name in ("DEEPTUTOR_BIND_HOST", "DEEPTUTOR_HOST"):
        override = os.environ.get(env_name, "").strip()
        if override:
            return override
    if is_running_in_container():
        return "0.0.0.0"
    return "127.0.0.1"


def extract_hostname(raw_host: str) -> str:
    """Parse an HTTP Host value into a canonical lowercase hostname, or '' if invalid."""
    text = str(raw_host or "").strip()
    if not text:
        return ""
    if any(ch in text for ch in (" ", "\t", "\r", "\n", "/", "\\", "@", "?", "#")):
        return ""
    try:
        parsed = urlsplit(f"http://{text}")
    except ValueError:
        return ""
    if parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password:
        return ""
    try:
        _ = parsed.port
    except ValueError:
        return ""
    return (parsed.hostname or "").strip().lower().rstrip(".")


def is_loopback_hostname(hostname: str) -> bool:
    """Return True for localhost, 127.0.0.0/8, and ::1."""
    clean = str(hostname or "").strip().lower().rstrip(".")
    if not clean:
        return False
    if clean == "localhost":
        return True
    try:
        return ipaddress.ip_address(clean).is_loopback
    except ValueError:
        return False


def is_private_ip_literal(hostname: str) -> bool:
    """Return True only for raw RFC1918 / ULA / link-local IP literals.

    Domain names always return False, so DNS rebinding cannot abuse this check.
    """
    clean = str(hostname or "").strip().lower()
    if not clean:
        return False
    try:
        addr = ipaddress.ip_address(clean)
    except ValueError:
        return False
    return bool(addr.is_private or addr.is_link_local) and not addr.is_loopback
