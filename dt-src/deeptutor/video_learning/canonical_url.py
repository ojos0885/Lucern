"""Canonical URL normalization, sensitive query stripping, and lightweight lecture checkpoints.

Shared across desktop Learning Browser sidecar routes and lecture workbench so volatile
auth/tracking parameters (``sign``, ``token``, ``timestamp``, ``ticket``, etc.) never
cause workspace hash drift or leak credentials into persisted state.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
import re
import sqlite3
import time
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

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
    "baidu_pan": frozenset({"path", "fsid", "category", "vmode"}),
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


def canonicalize_lecture_url(
    provider: str,
    raw_url: str,
    *,
    bvid: str = "",
    episode: int = 1,
) -> str:
    """Produce a deterministic, secret-free canonical URL for workspace/material identity."""
    prov = (provider or "").strip().lower()
    text = str(raw_url or "").strip()
    if not text:
        return ""

    if prov == "bilibili":
        bv_match = _BVID_RE.search(bvid or text)
        if bv_match:
            bv = bv_match.group(1)
            ep = max(1, min(999, int(episode or 1)))
            return (
                f"https://www.bilibili.com/video/{bv}/?p={ep}"
                if ep > 1
                else f"https://www.bilibili.com/video/{bv}/"
            )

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

    # Preserve non-secret SPA hash routes for Baidu/Quark netdisk (e.g. #/index?path=...)
    fragment = ""
    if prov in {"baidu_pan", "quark_pan"} and parsed.fragment:
        frag_path, _, frag_qs = parsed.fragment.partition("?")
        if frag_qs:
            f_kept = [
                (k, v)
                for k, v in parse_qsl(frag_qs, keep_blank_values=False)
                if not _is_sensitive_key(k)
            ]
            f_kept.sort(key=lambda item: (item[0].lower(), item[1]))
            fragment = f"{frag_path}?{urlencode(f_kept, doseq=True)}" if f_kept else frag_path
        else:
            fragment = frag_path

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
    episode: int = 1,
    current_seconds: float = 0.0,
    playback_rate: float = 1.0,
    scroll_y: float = 0.0,
    workspace_id: str = "",
    material_id: str = "",
    max_entries: int = 6,
) -> dict[str, Any]:
    """Persist or update a lecture checkpoint and trim older rows beyond ``max_entries``."""
    clean_url = canonicalize_lecture_url(provider, canonical_url, episode=episode)
    tab_id = checkpoint_tab_id(provider, clean_url, episode)
    now = time.time()
    sec = max(0.0, min(86400.0, float(current_seconds or 0.0)))
    rate = max(0.5, min(3.0, float(playback_rate or 1.0)))
    sy = max(0.0, float(scroll_y or 0.0))
    ep = max(1, min(999, int(episode or 1)))

    db_path.parent.mkdir(parents=True, exist_ok=True)
    with open_sqlite(db_path, timeout=15.0, row_factory=sqlite3.Row) as conn:
        ensure_lecture_checkpoints_table(conn)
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
                ORDER BY updated_at DESC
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
            ORDER BY updated_at DESC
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
