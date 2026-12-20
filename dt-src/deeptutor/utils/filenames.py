"""Portable filename normalization for stored user attachments."""

import hashlib
from pathlib import PurePath
import re

_UNSAFE_CHARS = re.compile(r'[<>:"/\\|?*]')
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def safe_filename(name: str) -> str:
    """Replace unsafe path / control characters; ``.`` / ``..`` become empty."""
    cleaned = _CONTROL_CHARS.sub("", _UNSAFE_CHARS.sub("_", name or "")).strip().strip(".")
    return cleaned


def attachment_prefix(attachment_id: str) -> str:
    """An ID namespace independent of Windows device names and path components."""
    return "a" + hashlib.sha256(attachment_id.encode("utf-8")).hexdigest()[:20] + "-"


def attachment_filename(attachment_id: str, display_name: str) -> str:
    """Keep display text in the message/URL and bind it to a short physical key."""
    return attachment_prefix(attachment_id) + attachment_name_suffix(display_name)


def attachment_name_suffix(display_name: str) -> str:
    """Stable display-name part of a stored key, independent of its attachment ID."""
    suffix = PurePath(display_name).suffix.lower()
    if not re.fullmatch(r"\.[a-z0-9]{1,12}", suffix):
        suffix = ".bin"
    name_key = hashlib.sha256(display_name.encode("utf-8")).hexdigest()[:12]
    return name_key + suffix
