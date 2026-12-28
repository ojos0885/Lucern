"""Dependency-free routing-index checks shared by runtime and wheel builds."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


def router_source_fingerprint(api_root: Path) -> str:
    root = api_root / "routers"
    digest = hashlib.sha256()
    # Git checkouts and packaged Windows overlays can encode the same Python
    # source with different line endings. Hash the source as Python reads it.
    for path in sorted(root.rglob("*.py"), key=lambda item: item.relative_to(root).parts):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def validate_router_index(api_root: Path) -> None:
    """Reject a server release that would silently disable deferred loading."""
    try:
        index = json.loads((api_root / "router_index.json").read_text(encoding="utf-8"))
        valid = (
            index.get("fingerprint") == router_source_fingerprint(api_root)
            and isinstance(index.get("routers"), dict)
            and bool(index["routers"])
        )
    except (OSError, ValueError, AttributeError):
        valid = False
    if not valid:
        raise ValueError(
            "API router index is missing or stale. Run scripts/build_router_index.py "
            "in the full development environment before packaging the server or desktop runtime."
        )
