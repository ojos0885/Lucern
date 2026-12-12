"""Canonical URL normalization, sensitive query stripping, and lightweight lecture checkpoints.

Shared across desktop Learning Browser sidecar routes and lecture workbench so volatile
auth/tracking parameters (``sign``, ``token``, ``timestamp``, ``ticket``, etc.) never
cause workspace hash drift or leak credentials into persisted state.
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
import re
import sqlite3
import time
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from deeptutor.services.storage.sqlite_conn import open_sqlite

ALL_LECTURE_PROVIDERS: tuple[str, ...] = (
    "youtube",
    "bilibili",
    "mooc",
    "baidu_pan",
    "quark_pan",
    "xuetangx",
    "chaoxing",
    "coursera",
    "edx",
    "yuketang",
    "ocw",
    "open163",
    "smartedu",
    "trusted",
    "local",
)

_BVID_RE = re.compile(r"\b(BV[0-9A-Za-z]{10})\b")
_YT_ID_RE = re.compile(r"^[\w-]{11}$")
_YT_LIST_RE = re.compile(r"^[\w-]{10,130}$")

# Sensitive / volatile query parameter names stripped before hashing, logging, or persisting.
SENSITIVE_QUERY_KEYS: frozenset[str] = frozenset(
    {
        "api_key",
        "api-key",
        "api_token",
        "token",
        "access_token",
        "id_token",
        "refresh_token",
        "key",
        "secret",
        "password",
        "passwd",
        "pwd",
        "sig",
        "sign",
        "signature",
        "ticket",
        "st",
        "code",
        "samlresponse",
        "samlrequest",
        "auth",
        "auth_key",
        "session_id",
        "sessdata",
        "bili_jct",
        "bduss",
        "x-amz-signature",
        "x-amz-credential",
        "x-amz-security-token",
        "x-amz-date",
        "x-amz-expires",
        "timestamp",
        "ts",
        "expires",
        "expire",
        "nonce",
        "spm_id_from",
        "vd_source",
        "from",
        "from_spmid",
        "share_source",
        "share_medium",
        "share_plat",
        "share_session_id",
        "share_tag",
        "share_times",
        "share_from",
        "bbid",
        "fbclid",
        "gclid",
        "msclkid",
    }
)

# Per-platform stable content keys preserved when canonicalizing URLs for workspace identity.
_PLATFORM_STABLE_KEYS: dict[str, frozenset[str]] = {
    "mooc": frozenset({"tid", "courseid", "id", "cid", "pid"}),
    "chaoxing": frozenset({"courseid", "clazzid", "chapterid", "cpi", "mooc2", "knowledgeid", "enc"}),
    "xuetangx": frozenset({"cid", "id", "lesson_id", "unit_id", "course_id"}),
    "baidu_pan": frozenset({"path", "fid", "fsid", "fs_id", "category"}),
    "quark_pan": frozenset({"fid", "pdir_fid", "path"}),
    "yuketang": frozenset({"cid", "classroom_id", "course_id", "lesson_id", "id"}),
    "coursera": frozenset({"id", "item"}),
    "edx": frozenset({"id", "unit", "block_id"}),
    "open163": frozenset({"mid", "pid", "id"}),
    "smartedu": frozenset({"contentid", "courseid", "id"}),
}


def _is_sensitive_key(name: str) -> bool:
    low = (name or "").strip().lower()
    return low in SENSITIVE_QUERY_KEYS or low.startswith("utm_") or low.startswith("x-amz-")


def strip_sensitive_query_params(raw_url: str) -> str:
    """Return URL with volatile auth/tracking query params and credential userinfo removed."""
    text = str(raw_url or "").strip()
    if not text:
        return ""
    try:
        parsed = urlsplit(text)
    except ValueError:
        return text
    if not parsed.scheme or not parsed.hostname:
        return text
    host = parsed.hostname.lower().rstrip(".")
    netloc = f"[{host}]" if ":" in host else host
    if parsed.port and not (
        (parsed.scheme == "https" and parsed.port == 443)
        or (parsed.scheme == "http" and parsed.port == 80)
    ):
        netloc = f"{netloc}:{parsed.port}"
    kept = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if not _is_sensitive_key(k)
    ]
    query = urlencode(kept, doseq=True)
    return urlunsplit((parsed.scheme.lower(), netloc, parsed.path or "/", query, ""))


class LectureIdentityError(ValueError):
    """A provisional or conflicting address cannot safely identify a lecture."""


def require_resolved_lecture(raw_url: str) -> None:
    host = (urlsplit(raw_url).hostname or "").lower().rstrip(".")
    if host in {"b23.tv", "youtu.be"} or host.endswith(".b23.tv"):
        raise LectureIdentityError("Open the resolved video before saving this lecture.")


def bilibili_identity(
    url: str, *, bvid: str = "", episode: int | None = None, material_id: str = ""
) -> tuple[str, int, str]:
    """Resolve explicit identities together. Missing p is not an explicit P1."""
    require_resolved_lecture(url)
    parsed = urlsplit(url)
    match = _BVID_RE.search(parsed.path)
    bv = match.group(1) if match else bvid
    if not _BVID_RE.fullmatch(bv) or (bvid and bv.lower() != bvid.lower()):
        raise LectureIdentityError("Missing or conflicting Bilibili BV identifier.")
    parts = [v for k, v in parse_qsl(parsed.query, keep_blank_values=True) if k == "p"]
    if episode is not None:
        parts.append(str(episode))
    if material_id:
        bound = re.fullmatch(r"bili_(bv[a-z0-9]{10})_p([1-9][0-9]{0,2})", material_id, re.I)
        if not bound or bound[1].lower() != bv.lower():
            raise LectureIdentityError("The material does not match this Bilibili video.")
        parts.append(bound[2])
    if any(not re.fullmatch(r"[0-9]{1,3}", part) or not int(part) for part in parts):
        raise LectureIdentityError("Bilibili episode must be between 1 and 999.")
    if len({int(part) for part in parts}) > 1:
        raise LectureIdentityError("The URL and material refer to different Bilibili episodes.")
    ep = int(parts[0]) if parts else 1
    url = f"https://www.bilibili.com/video/{bv}/" + (f"?p={ep}" if ep > 1 else "")
    return bv, ep, url


# Mirrored in learning-browser-policy.mjs. Unknown hash parameters never enter a key.
NETDISKS = frozenset({"baidu_pan", "quark_pan"})


def _disk_query(provider: str, raw: str) -> str:
    return urlencode(sorted(
        (k.lower(), v) for k, v in parse_qsl(raw)
        if k.lower() in _PLATFORM_STABLE_KEYS[provider]
    ))


def _disk_fragment(provider: str, raw: str) -> str:
    path, separator, query = raw.partition("?")
    if not separator and "=" in path:
        path, query = "", path
    if path and not re.fullmatch(r"/(?:index|list|home|video|file|share|disk)(?:/[^?#&=]*)?", path):
        return ""
    stable = _disk_query(provider, query)
    return quote(path, safe="/%:@-._~!$'()*+,;") + (f"?{stable}" if stable else "")


def legacy_disk_root(provider: str, url: str) -> bool:
    parsed = urlsplit(url)
    return (
        provider in NETDISKS and not parsed.fragment and not _disk_query(provider, parsed.query)
        and parsed.path.rstrip("/") in {"", "/disk", "/disk/main", "/disk/home", "/list"}
    )


def canonicalize_lecture_url(
    provider: str,
    raw_url: str,
    *,
    bvid: str = "",
    episode: int | None = None,
) -> str:
    """Produce a deterministic, secret-free canonical URL for workspace/material identity."""
    prov = (provider or "").strip().lower()
    text = str(raw_url or "").strip()
    if not text:
        return ""
    if prov == "bilibili":
        return bilibili_identity(text, bvid=bvid, episode=episode)[2]

    try:
        parsed = urlsplit(text)
    except ValueError:
        return text

    scheme = (parsed.scheme or "https").lower()
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        return text

    if prov == "youtube" or host in {"youtu.be", "youtube.com"} or host.endswith(".youtube.com"):
        params = dict(parse_qsl(parsed.query, keep_blank_values=False))
        vid = ""
        if host == "youtu.be":
            vid = parsed.path.lstrip("/").split("/", 1)[0]
        elif parsed.path == "/watch":
            vid = params.get("v", "")
        else:
            m = re.match(r"^/(?:shorts|embed|live)/([\w-]{11})", parsed.path)
            if m:
                vid = m.group(1)
        if _YT_ID_RE.match(vid):
            q: list[tuple[str, str]] = [("v", vid)]
            lst = params.get("list", "")
            if _YT_LIST_RE.match(lst):
                q.append(("list", lst))
            return urlunsplit(("https", "www.youtube.com", "/watch", urlencode(q), ""))

    netloc = f"[{host}]" if ":" in host else host
    if parsed.port and not (
        (scheme == "https" and parsed.port == 443) or (scheme == "http" and parsed.port == 80)
    ):
        netloc = f"{netloc}:{parsed.port}"

    raw_pairs = parse_qsl(parsed.query, keep_blank_values=False)
    stable_keys = _PLATFORM_STABLE_KEYS.get(prov)
    kept: list[tuple[str, str]] = []
    for k, v in raw_pairs:
        low = k.lower()
        if _is_sensitive_key(low):
            continue
        if stable_keys is not None:
            if low in stable_keys:
                kept.append((k, v))
        else:
            kept.append((k, v))
    kept.sort(key=lambda item: (item[0].lower(), item[1]))
    query = urlencode(kept, doseq=True)

    fragment = ""
    if prov in NETDISKS:
        query = _disk_query(prov, parsed.query)
        fragment = _disk_fragment(prov, parsed.fragment)

    path = parsed.path or "/"
    return urlunsplit((scheme, netloc, path, query, fragment))


def checkpoint_tab_id(provider: str, canonical_url: str, episode: int = 1) -> str:
    digest = hashlib.sha256(
        f"{provider}|{canonical_url}|p{max(1, int(episode or 1))}".encode("utf-8")
    ).hexdigest()[:16]
    return f"tab_{digest}"


def ensure_lecture_checkpoints_table(conn: sqlite3.Connection) -> None:
    """Create the lightweight recent-6 lecture session checkpoints table if missing."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS lecture_session_checkpoints (
            tab_id TEXT PRIMARY KEY,
            canonical_url TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            provider TEXT NOT NULL DEFAULT 'trusted',
            episode INTEGER NOT NULL DEFAULT 1,
            current_seconds REAL NOT NULL DEFAULT 0.0,
            playback_rate REAL NOT NULL DEFAULT 1.0,
            scroll_y REAL NOT NULL DEFAULT 0.0,
            workspace_id TEXT NOT NULL DEFAULT '',
            material_id TEXT NOT NULL DEFAULT '',
            updated_at REAL NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_lsc_updated_at ON lecture_session_checkpoints(updated_at DESC)"
    )


def upsert_lecture_checkpoint(
    db_path: Path,
    *,
    canonical_url: str,
    title: str = "",
    provider: str = "trusted",
    episode: int | None = None,
    current_seconds: float = 0.0,
    position_verified: bool = False,
    playback_rate: float = 1.0,
    scroll_y: float = 0.0,
    workspace_id: str = "",
    material_id: str = "",
    max_entries: int = 6,
) -> dict[str, Any]:
    """Persist or update a lecture checkpoint and trim older rows beyond ``max_entries``."""
    require_resolved_lecture(canonical_url)
    if provider == "bilibili":
        _, episode, clean_url = bilibili_identity(canonical_url, episode=episode, material_id=material_id)
    else:
        clean_url = canonicalize_lecture_url(provider, canonical_url)
    if legacy_disk_root(provider, clean_url):
        raise LectureIdentityError("Select a specific netdisk file before saving.")
    tab_id = checkpoint_tab_id(provider, clean_url, episode or 1)
    sec = max(0.0, min(86400.0, float(current_seconds or 0.0)))
    rate = max(0.5, min(3.0, float(playback_rate or 1.0)))
    sy = max(0.0, float(scroll_y or 0.0))
    ep = max(1, min(999, int(episode or 1)))

    db_path.parent.mkdir(parents=True, exist_ok=True)
    with open_sqlite(db_path, timeout=15.0, row_factory=sqlite3.Row) as conn:
        conn.execute("BEGIN IMMEDIATE")
        ensure_lecture_checkpoints_table(conn)
        latest = conn.execute("SELECT MAX(updated_at) FROM lecture_session_checkpoints").fetchone()[0]
        now = max(time.time(), math.nextafter(float(latest or 0), math.inf))
        if sec == 0 and not position_verified:
            previous = conn.execute(
                "SELECT current_seconds FROM lecture_session_checkpoints WHERE tab_id=?", (tab_id,)
            ).fetchone()
            if previous is not None:
                sec = previous[0]
        conn.execute(
            """
            INSERT INTO lecture_session_checkpoints(
                tab_id, canonical_url, title, provider, episode,
                current_seconds, playback_rate, scroll_y, workspace_id, material_id, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(tab_id) DO UPDATE SET
                canonical_url = excluded.canonical_url,
                title = CASE WHEN excluded.title != '' THEN excluded.title ELSE lecture_session_checkpoints.title END,
                provider = excluded.provider,
                episode = excluded.episode,
                current_seconds = excluded.current_seconds,
                playback_rate = excluded.playback_rate,
                scroll_y = excluded.scroll_y,
                workspace_id = CASE WHEN excluded.workspace_id != '' THEN excluded.workspace_id ELSE lecture_session_checkpoints.workspace_id END,
                material_id = CASE WHEN excluded.material_id != '' THEN excluded.material_id ELSE lecture_session_checkpoints.material_id END,
                updated_at = excluded.updated_at
            """,
            (
                tab_id,
                clean_url,
                (title or "").strip()[:240],
                (provider or "trusted").strip()[:32],
                ep,
                sec,
                rate,
                sy,
                (workspace_id or "").strip()[:160],
                (material_id or "").strip()[:160],
                now,
            ),
        )
        # Keep only the most recent `max_entries` checkpoints (lightweight single-view stack)
        conn.execute(
            """
            DELETE FROM lecture_session_checkpoints
            WHERE tab_id NOT IN (
                SELECT tab_id FROM lecture_session_checkpoints
                ORDER BY updated_at DESC, rowid DESC
                LIMIT ?
            )
            """,
            (max(1, int(max_entries)),),
        )
    return {
        "tab_id": tab_id,
        "canonical_url": clean_url,
        "title": (title or "").strip()[:240],
        "provider": (provider or "trusted").strip()[:32],
        "episode": ep,
        "current_seconds": sec,
        "playback_rate": rate,
        "scroll_y": sy,
        "workspace_id": (workspace_id or "").strip()[:160],
        "material_id": (material_id or "").strip()[:160],
        "updated_at": now,
    }


def list_lecture_checkpoints(db_path: Path, *, limit: int = 6) -> list[dict[str, Any]]:
    """Return the most recent lecture checkpoints (newest first)."""
    if not db_path.is_file():
        return []
    with open_sqlite(db_path, timeout=15.0, row_factory=sqlite3.Row) as conn:
        ensure_lecture_checkpoints_table(conn)
        rows = conn.execute(
            """
            SELECT tab_id, canonical_url, title, provider, episode,
                   current_seconds, playback_rate, scroll_y, workspace_id, material_id, updated_at
            FROM lecture_session_checkpoints
            ORDER BY updated_at DESC, rowid DESC
            LIMIT ?
            """,
            (max(1, min(20, int(limit))),),
        ).fetchall()
    return [dict(row) for row in rows]


def delete_lecture_checkpoint(db_path: Path, tab_id: str) -> bool:
    """Remove a single lecture checkpoint tab by ``tab_id``."""
    clean_id = str(tab_id or "").strip()
    if not clean_id or not db_path.is_file():
        return False
    with open_sqlite(db_path, timeout=15.0, row_factory=sqlite3.Row) as conn:
        ensure_lecture_checkpoints_table(conn)
        cur = conn.execute(
            "DELETE FROM lecture_session_checkpoints WHERE tab_id = ?",
            (clean_id,),
        )
        conn.commit()
        return cur.rowcount > 0
