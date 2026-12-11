"""YouTube playback links and stable video identities."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from deeptutor.reading.models import ReadingError

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
}
_YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")

@dataclass(frozen=True, slots=True)
class YouTubeRequest:
    video_id: str
    canonical_url: str
    entry_time_seconds: int = 0


def youtube_video_id(url: str) -> str | None:
    try:
        return parse_youtube_url(url).video_id
    except (ReadingError, ValueError):
        return None


def parse_timestamp(value: Any) -> int:
    raw = str(value or "").strip().lower()
    if raw.isdigit():
        return max(0, int(raw))
    match = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", raw)
    if not match or not any(match.groups()):
        return 0
    hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return max(0, hours * 3600 + minutes * 60 + seconds)


def parse_youtube_url(value: str) -> YouTubeRequest:
    """Parse every native YouTube URL shape accepted by the player.

    Tracking parameters are deliberately dropped.  A stable canonical URL
    deduplicates watch/Shorts/Live/embed links for the same video while keeping
    an explicit entry timestamp.
    """

    parsed = urlparse((value or "").strip().strip("`\"'"))
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ReadingError("YouTube URL must use HTTP or HTTPS")
    if parsed.username is not None or parsed.password is not None:
        raise ReadingError("Use a public YouTube video link without credentials")
    host = (parsed.hostname or "").lower().rstrip(".")
    query = parse_qs(parsed.query)
    candidate = ""
    if host == "youtu.be":
        candidate = parsed.path.strip("/").split("/", 1)[0]
    elif host in YOUTUBE_HOSTS:
        if parsed.path == "/watch":
            candidate = query.get("v", [""])[0]
        elif parsed.path.startswith(("/shorts/", "/live/", "/embed/")):
            parts = parsed.path.split("/", 2)
            candidate = parts[2].split("/", 1)[0] if len(parts) > 2 else ""
    if not _YOUTUBE_ID.fullmatch(candidate):
        raise ReadingError("Unsupported or invalid YouTube URL")
    entry = parse_timestamp(query.get("t", query.get("start", ["0"]))[0])
    canonical_query = urlencode({"t": entry}) if entry else ""
    canonical = urlunparse(("https", "youtu.be", f"/{candidate}", "", canonical_query, ""))
    return YouTubeRequest(candidate, canonical, entry)


