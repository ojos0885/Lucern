"""Resolve a lesson to an ordered public playlist without downloading any media."""

from __future__ import annotations

import json
import re
import sys
from threading import Lock
import time
from urllib.parse import parse_qs, urlsplit
from weakref import WeakValueDictionary

from pydantic import ValidationError

from deeptutor.reading.media_assets import dependencies_path
from deeptutor.reading.models import ReadingError
from deeptutor.reading.series_models import CourseChoice, CourseEpisode, CourseSnapshot
from deeptutor.services.file_io import atomic_write_json
from deeptutor.services.network_gateway import application_http_options

_MIT_LINEAR_ALGEBRA = frozenset("13r9QY6cmjc 23LLB9mNJvc 2IdtqGM6KWU 5hO3MrzPa0A 6-wh6yvk6uc 8MF3pz-oYHo 8o5Cmfpeo6g 9Q1q7s1jTzU FX4C-JpTFgY Go2aLo7ZOlU HgC1l_6ySkc IZqwi0wJovM JibVXBElKL0 M0Sa8fLOajA Nx0lRBaXoz4 QNpj-gOXW9M QVKj3LADCnA RWvi4Vx4CDc Ts3o2I8_Mxc VqP2tREMvt0 Y_Ac6KiQ1t0 YzZUIYRCE38 ZK3O402wf1c l88D4r74gtM lXNXrLcoerU nHlE7EgJFds osh80YCg_GM sFxA8eIS6tA srxexLishgY uNsCkP9mgRk umt6BB1nJ4w vF7eyJ2g3kU vGkn-3NFGck yjBerM5jWsc z_zYQHmrh08".split())
_LIST = re.compile(r"[A-Za-z0-9_-]{10,130}\Z")
_VIDEO = re.compile(r"[A-Za-z0-9_-]{11}\Z")
_PLAYLIST_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
_COMPLETE_TTL = 86400
_PARTIAL_TTL = 60
_CACHE_VERSION = 2
_locks = WeakValueDictionary()
_locks_guard = Lock()


def playlist_id(value):
    if not isinstance(value, str):
        return ""
    value = value.strip()
    if _LIST.fullmatch(value):
        return value
    try:
        url = urlsplit(value)
        if url.scheme in {"https", "http"} and url.hostname in _PLAYLIST_HOSTS and url.username is None and url.password is None:
            ids = parse_qs(url.query).get("list", [])
            if len(ids) == 1 and _LIST.fullmatch(ids[0]):
                return ids[0]
    except ValueError:
        pass
    return ""


def directory(store):
    return store.root / ".video-jobs" / ".playlists"


def _read(path):
    try:
        data = json.loads(path.read_bytes())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _stored(path):
    data = _read(path)
    if not data or data.get("id") != path.stem.removeprefix("list-"):
        return None, {}
    try:
        snapshot = CourseSnapshot.model_validate(data)
        positions = [row.position for row in snapshot.items]
        if positions != sorted(set(positions)):
            return None, {}
        if snapshot.complete and snapshot.expected is not None and (
            snapshot.expected != len(positions) or any(n != pos for n, pos in enumerate(positions, 1))
        ):
            return None, {}
    except ValidationError:
        return None, {}
    return snapshot, data


def _lock_for(path):
    with _locks_guard:
        return _locks.setdefault(path, Lock())


def remember_source_playlist(store, video, url):
    """Keep the list supplied with a watch URL, without slowing down video open."""
    ident = playlist_id(url)
    if ident and _VIDEO.fullmatch(video):
        path = directory(store) / f"for-{video}.json"
        with _lock_for(path):
            previous = _read(path)
            if previous.get("list") != ident or previous.get("kind") not in {"selected", "source_link"}:
                atomic_write_json(path, {"list": ident, "kind": "source_link"})


class _ExtractionLog:
    problem = None

    def debug(self, *_args):
        pass

    def warning(self, message):
        text = str(message).lower()
        if any(word in text for word in ("incomplete", "continuation", "giving up", "unable to download")):
            self.problem = "pagination_interrupted"
        elif "hidden" in text and "unavailable" in text and self.problem is None:
            self.problem = "hidden_entries"

    def error(self, *_args):
        self.problem = "pagination_interrupted"


def _episode(entry, position, seen):
    entry = entry or {}
    raw_id = entry.get("id") or ""
    vid = raw_id if isinstance(raw_id, str) and _VIDEO.fullmatch(raw_id) else ""
    title = str(entry.get("title") or "").strip()
    label = title.lower()
    availability = entry.get("availability")
    reason = None
    if label == "[private video]" or availability == "private":
        reason = "private"
    elif label == "[deleted video]":
        reason = "deleted"
    elif availability in {"premium_only", "subscriber_only", "needs_auth"}:
        reason = "restricted"
    elif not vid or label in {"[unavailable video]", "[unavailable]"}:
        reason = "unavailable"
    duplicate = seen.get(vid)
    if vid and duplicate is None:
        seen[vid] = position
    return CourseEpisode(position=position, id=vid, title=title, available=reason is None,
                         unavailable_reason=reason, duplicate_of=duplicate)


def _read_entries(info, log, snapshot):
    count = info.get("playlist_count")
    if count is not None and str(count).isascii() and str(count).isdigit():
        snapshot.expected = int(count)
    snapshot.title = str(info.get("title") or "")
    seen = {}
    previous = 0
    for entry in info["entries"]:
        supplied = (entry or {}).get("playlist_index")
        position = supplied if type(supplied) is int and supplied > previous else previous + 1
        if position != previous + 1:
            snapshot.reason = "count_mismatch"
        snapshot.items.append(_episode(entry, position, seen))
        previous = position
    # The extractor may first announce hidden videos, then reload them. A full
    # declared count after that reload includes the unavailable placeholders.
    if log.problem != "hidden_entries" or snapshot.expected != len(snapshot.items):
        snapshot.reason = log.problem or snapshot.reason
    if snapshot.expected is None:
        snapshot.reason = snapshot.reason or ("total_unknown" if snapshot.items else "source_unavailable")
    if snapshot.expected is not None and len(snapshot.items) != snapshot.expected:
        snapshot.reason = snapshot.reason or "count_mismatch"
    snapshot.complete = snapshot.reason is None


def _fetch(ident):
    snapshot = CourseSnapshot(id=ident, checked=time.time())
    url = "https://www.youtube.com/playlist?list=" + ident
    log = _ExtractionLog()
    try:
        vendor = str(dependencies_path())
        if vendor not in sys.path:
            sys.path.append(vendor)
        from yt_dlp import YoutubeDL

        options = {"extract_flat": True, "skip_download": True, "ignoreconfig": True, "quiet": True,
                   "cachedir": False, "socket_timeout": 15, "retries": 1, "extractor_retries": 1,
                   "logger": log, **application_http_options(url)}
        with YoutubeDL(options) as dl:
            # The raw iterator yields each continuation page. Eager processing loses its
            # already-seen entries if the source disconnects halfway through the list.
            info = dl.extract_info(url, download=False, process=False)
            if not info or info.get("id") != ident or info.get("entries") is None:
                snapshot.reason = "source_unavailable"
            else:
                _read_entries(info, log, snapshot)
    except Exception:
        # Extractor and transport exceptions can contain private network information.
        snapshot.reason = "pagination_interrupted" if snapshot.items else "source_unavailable"
    return snapshot


def _has(snapshot, video):
    return any(row.id == video for row in snapshot.items)


def _load(root, ident, refresh):
    path = root / f"list-{ident}.json"
    requested_at = time.time()
    with _lock_for(path):
        old, metadata = _stored(path)
        if old is not None and metadata.get("version") == _CACHE_VERSION:
            attempted = metadata.get("failed_at")
            if type(attempted) in (int, float) and (attempted >= requested_at or
                    (not refresh and 0 <= requested_at - attempted < _PARTIAL_TTL)):
                reason = metadata.get("failure_reason")
                if reason in {"source_unavailable", "pagination_interrupted", "hidden_entries", "count_mismatch", "total_unknown"}:
                    return old.model_copy(update={"reason": reason}), True
            ttl = _COMPLETE_TTL if old.complete else _PARTIAL_TTL
            if attempted is None and (old.checked >= requested_at or (not refresh and 0 <= requested_at - old.checked < ttl)):
                return old, False
        fresh = _fetch(ident)
        fresh.checked = time.time()
        if old is not None and not fresh.complete:
            # Never replace a verified directory with the first page of a failed refresh.
            old_prefix = [row.id for row in old.items[:len(fresh.items)]]
            if old.complete or (len(old.items) > len(fresh.items) and old_prefix == [r.id for r in fresh.items]):
                atomic_write_json(path, {**old.model_dump(), "version": _CACHE_VERSION,
                                         "failed_at": time.time(), "failure_reason": fresh.reason})
                return old.model_copy(update={"reason": fresh.reason}), True
        atomic_write_json(path, {**fresh.model_dump(), "version": _CACHE_VERSION})
        return fresh, False


def _choices(root, video, exclude):
    choices = {}
    for path in root.glob("list-*.json"):
        ident = path.stem.removeprefix("list-")
        if not _LIST.fullmatch(ident) or ident in exclude:
            continue
        snapshot, _ = _stored(path)
        if snapshot is not None and _has(snapshot, video):
            choices[ident] = CourseChoice(id=ident, title=snapshot.title)
    known = "PL49CF3715CB9EF31D"
    if video in _MIT_LINEAR_ALGEBRA and known not in exclude:
        choices.setdefault(known, CourseChoice(id=known))
    return [choices[key] for key in sorted(choices)]


def catalog(store, video, selected="", refresh=False):
    if not isinstance(video, str) or not _VIDEO.fullmatch(video):
        raise ReadingError("invalid_video")
    root = directory(store)
    binding = root / f"for-{video}.json"
    saved = _read(binding)
    ident = playlist_id(selected)
    if selected and not ident:
        raise ReadingError("invalid_playlist")
    source = "selected"
    if not ident:
        # Older bindings were also written by automatic discovery. Only an explicit
        # choice may break a tie between two observed courses containing the lesson.
        if saved.get("kind") in {"selected", "source_link"}:
            ident = playlist_id(saved.get("list"))
        source = "source_link" if saved.get("kind") == "source_link" else "saved"
    excluded = set()
    while True:
        if not ident:
            choices = _choices(root, video, excluded)
            if len(choices) != 1:
                return {**CourseSnapshot(id="").model_dump(), "status": "ambiguous" if choices else "needs_playlist",
                        "source": "none", "received": 0, "membership_confirmed": False, "stale": False,
                        "candidates": [choice.model_dump() for choice in choices]}
            ident = choices[0].id
            source = "known_course" if video in _MIT_LINEAR_ALGEBRA and ident == "PL49CF3715CB9EF31D" else "cached_membership"
        snapshot, stale = _load(root, ident, refresh)
        member = _has(snapshot, video)
        if not member and snapshot.complete and not stale:
            if selected:
                raise ReadingError("video_not_in_playlist")
            excluded.add(ident)
            ident = ""
            continue
        if selected and member:
            with _lock_for(binding):
                if _read(binding) != {"list": ident, "kind": "selected"}:
                    atomic_write_json(binding, {"list": ident, "kind": "selected"})
        if stale:
            status = "stale"
        elif snapshot.complete:
            status = "complete"
        elif snapshot.items:
            status = "partial"
        else:
            status = "unavailable"
        return {**snapshot.model_dump(), "source": source, "status": status, "received": len(snapshot.items),
                "stale": stale, "membership_confirmed": member, "candidates": []}
