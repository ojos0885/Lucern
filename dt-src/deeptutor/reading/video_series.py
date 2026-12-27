"""Resolve a lesson to an ordered public playlist without downloading any media."""

from __future__ import annotations

from contextlib import contextmanager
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

_MIT_LINEAR_ALGEBRA = frozenset(
    "13r9QY6cmjc 23LLB9mNJvc 2IdtqGM6KWU 5hO3MrzPa0A 6-wh6yvk6uc 8MF3pz-oYHo 8o5Cmfpeo6g 9Q1q7s1jTzU FX4C-JpTFgY Go2aLo7ZOlU HgC1l_6ySkc IZqwi0wJovM JibVXBElKL0 M0Sa8fLOajA Nx0lRBaXoz4 QNpj-gOXW9M QVKj3LADCnA RWvi4Vx4CDc Ts3o2I8_Mxc VqP2tREMvt0 Y_Ac6KiQ1t0 YzZUIYRCE38 ZK3O402wf1c l88D4r74gtM lXNXrLcoerU nHlE7EgJFds osh80YCg_GM sFxA8eIS6tA srxexLishgY uNsCkP9mgRk umt6BB1nJ4w vF7eyJ2g3kU vGkn-3NFGck yjBerM5jWsc z_zYQHmrh08".split()
)
_LIST = re.compile(r"[A-Za-z0-9_-]{10,130}\Z")
_VIDEO = re.compile(r"[A-Za-z0-9_-]{11}\Z")
_BVID = re.compile(r"BV[0-9A-Za-z]{10}\Z")
_BVID_SEARCH = re.compile(r"(?:^|/)(BV[0-9A-Za-z]{10})(?:/|$|\?)")
_BILI_EPISODE_ID = re.compile(r"(BV[0-9A-Za-z]{10})\?p=([1-9][0-9]{0,2})\Z")
_PLAYLIST_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
}
_BILIBILI_HOSTS = {"bilibili.com", "www.bilibili.com", "m.bilibili.com"}
_COMPLETE_TTL = 86400
_PARTIAL_TTL = 60
_CACHE_VERSION = 2
_locks = WeakValueDictionary()
_locks_guard = Lock()

# Whisper / STT hallucination & gibberish leak guards (zero gibberish leak).
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufffd]+")
_REPEAT_CHAR_RUN_RE = re.compile(r"(.)\1{5,}")
_REPEAT_PHRASE_RE = re.compile(r"(\S{2,16})(?:\s*[,，。!！?？、]?\s*\1){2,}", re.IGNORECASE)
_STT_BOILERPLATE_RE = re.compile(
    r"^(?:请不吝点赞(?:[\s,，、。!！]*(?:订阅|转发|打赏|支持|收藏|评论|投币|关注))*|"
    r"(?:一键三连|点赞|订阅|转发|投币|收藏|关注)(?:[\s,，、。!！]*(?:点赞|订阅|转发|投币|收藏|关注|打赏)){1,}|"
    r"谢谢观看|感谢观看|感谢收看|欢迎订阅|感谢大家观看|我们下期再见|"
    r"字幕由.*提供|中文字幕|优优独播剧场|请订阅我的频道|"
    r"thanks?\s+for\s+watching[.!]*|subscribe\s+to\s+(?:our|my)\s+channel[.!]*|"
    r"subtitles?\s+by\s+amara\.org|mbc\s*뉴스.*)\s*$",
    re.IGNORECASE,
)
_HIGH_DENSITY_MARKERS_RE = re.compile(
    r"(?:定理|引理|推论|证明|推导|公式|定义|边界|条件|核心|结论|例题|重点|注意|易错|总结|归纳|"
    r"\btheorem\b|\blemma\b|\bcorollary\b|\bproof\b|\bdefinition\b|\bformula\b|\bkey\s+(?:idea|point)\b|\bexample\b|\bwarning\b)",
    re.IGNORECASE,
)
_MATH_SIGNAL_RE = re.compile(r"[=≈≠≤≥∑∫∂∇√λθπΔαβγ∞→⇒⇔]|\$[^$]+\$|\\[a-zA-Z]+")


def is_stt_gibberish(text: str) -> bool:
    """Return True when *text* looks like STT/Whisper hallucination, mojibake, or symbol noise."""
    if not isinstance(text, str):
        return True
    raw = text.strip()
    if not raw:
        return True
    if "\ufffd" in raw:
        return True
    if _CONTROL_CHARS_RE.search(raw):
        return True
    cleaned = re.sub(r"\s+", " ", raw).strip()
    if _STT_BOILERPLATE_RE.fullmatch(cleaned):
        return True
    if _REPEAT_CHAR_RUN_RE.search(cleaned):
        return True
    if _REPEAT_PHRASE_RE.search(cleaned):
        return True
    # High non-semantic symbol/punctuation ratio (e.g. "### ??? /// @@@")
    semantic_chars = re.findall(r"[A-Za-z0-9\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", cleaned)
    non_space = re.sub(r"\s+", "", cleaned)
    if len(non_space) >= 4 and (len(semantic_chars) / len(non_space)) < 0.35:
        return True
    # Repeated single-word token loop like "the the the the" or "嗯 嗯 嗯 嗯"
    tokens = re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]", cleaned.lower())
    if len(tokens) >= 6:
        most_common = max(tokens.count(tok) for tok in set(tokens))
        if most_common / len(tokens) >= 0.72:
            return True
    return False


def sanitize_stt_transcript_text(text: str) -> str:
    """Clean control noise and suppress STT gibberish/hallucinations completely."""
    if not isinstance(text, str):
        return ""
    if is_stt_gibberish(text):
        return ""
    stripped = _CONTROL_CHARS_RE.sub("", text).strip()
    stripped = re.sub(r"\s+", " ", stripped)
    if not stripped or is_stt_gibberish(stripped):
        return ""
    return stripped


def detect_high_density_segments(
    segments: list[dict[str, object]] | tuple[dict[str, object], ...],
    *,
    max_hints: int = 5,
    min_gap_seconds: float = 45.0,
) -> list[dict[str, object]]:
    """Identify high-information segments for non-interruptive light hints with zero STT gibberish leak."""
    scored: list[tuple[float, int, float, str, str]] = []
    for idx, seg in enumerate(segments):
        if not isinstance(seg, dict):
            continue
        raw_text = str(seg.get("text") or "")
        clean = sanitize_stt_transcript_text(raw_text)
        if not clean or len(clean) < 8:
            continue
        locator = int(seg.get("locator") or (idx + 1))
        ts = float(
            seg.get("timestamp_seconds") or seg.get("start_seconds") or seg.get("start") or 0.0
        )
        if ts < 0:
            ts = 0.0
        score = 0.0
        marker_hits = _HIGH_DENSITY_MARKERS_RE.findall(clean)
        if marker_hits:
            score += 3.0 + min(2.0, 0.8 * len(marker_hits))
        math_hits = _MATH_SIGNAL_RE.findall(clean)
        if math_hits:
            score += 2.2 + min(2.0, 0.6 * len(math_hits))
        unique_tokens = set(re.findall(r"[A-Za-z]{3,}|[\u4e00-\u9fff]{2,}", clean.lower()))
        if len(unique_tokens) >= 5:
            score += min(2.0, len(unique_tokens) * 0.22)
        if score >= 3.0:
            reason = "formula" if math_hits else "concept"
            scored.append((score, locator, ts, clean[:64], reason))

    scored.sort(key=lambda row: (-row[0], row[2]))
    chosen: list[dict[str, object]] = []
    for score, locator, ts, label, reason in scored:
        if any(abs(ts - float(item["timestamp_seconds"])) < min_gap_seconds for item in chosen):
            continue
        sec_int = max(0, int(round(ts)))
        hours = sec_int // 3600
        mins = (sec_int % 3600) // 60
        secs = sec_int % 60
        time_label = f"{hours}:{mins:02d}:{secs:02d}" if hours > 0 else f"{mins:02d}:{secs:02d}"
        chosen.append(
            {
                "locator": locator,
                "timestamp_seconds": round(ts, 2),
                "time_label": time_label,
                "label": label,
                "reason": reason,
                "score": round(score, 2),
            }
        )
        if len(chosen) >= max(1, max_hints):
            break
    chosen.sort(key=lambda item: float(item["timestamp_seconds"]))
    return chosen


def bilibili_video_parts(value: str) -> tuple[str, int] | None:
    """Parse a Bilibili video URL or BV identifier with optional `?p=N` multi-P index (1..999)."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    direct_ep = _BILI_EPISODE_ID.fullmatch(text)
    if direct_ep:
        return direct_ep.group(1), int(direct_ep.group(2))
    if _BVID.fullmatch(text):
        return text, 1
    try:
        parsed = urlsplit(text)
    except ValueError:
        return None
    if (
        parsed.scheme not in {"https", "http"}
        or parsed.username is not None
        or parsed.password is not None
    ):
        return None
    host = (parsed.hostname or "").lower().rstrip(".")
    if host not in _BILIBILI_HOSTS:
        return None
    match = _BVID_SEARCH.search(parsed.path or "")
    if not match:
        return None
    bvid = match.group(1)
    p_values = parse_qs(parsed.query, keep_blank_values=True).get("p")
    if not p_values:
        return bvid, 1
    if len(p_values) != 1:
        return None
    raw_p = p_values[0].strip()
    if not re.fullmatch(r"[1-9][0-9]{0,2}", raw_p):
        return None
    return bvid, int(raw_p)


def bilibili_episode_id(bvid: str, part: int = 1) -> str:
    return f"{bvid}?p={max(1, int(part))}"


def bilibili_episode_url(bvid: str, part: int = 1) -> str:
    ep = max(1, int(part))
    return f"https://www.bilibili.com/video/{bvid}/" + (f"?p={ep}" if ep > 1 else "")


def playlist_id(value):
    if not isinstance(value, str):
        return ""
    value = value.strip()
    if _LIST.fullmatch(value):
        return value
    try:
        url = urlsplit(value)
        if (
            url.scheme in {"https", "http"}
            and url.hostname in _PLAYLIST_HOSTS
            and url.username is None
            and url.password is None
        ):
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
        if (
            snapshot.complete
            and snapshot.expected is not None
            and (
                snapshot.expected != len(positions)
                or any(n != pos for n, pos in enumerate(positions, 1))
            )
        ):
            return None, {}
    except ValidationError:
        return None, {}
    return snapshot, data


class _DirectoryAccess:
    def __init__(self) -> None:
        self.lock = Lock()
        self.revision = 0


@contextmanager
def _lock_for(path):
    with _locks_guard:
        access = _locks.setdefault(path, _DirectoryAccess())
        seen = access.revision
    with access.lock:
        # Only a committed refresh during this wait satisfies another refresh.
        yield access, access.revision != seen


def remember_source_playlist(store, video, url):
    """Keep the list supplied with a watch URL, without slowing down video open."""
    ident = playlist_id(url)
    if ident and _VIDEO.fullmatch(video):
        path = directory(store) / f"for-{video}.json"
        with _lock_for(path):
            previous = _read(path)
            if previous.get("list") != ident or previous.get("kind") not in {
                "selected",
                "source_link",
            }:
                atomic_write_json(path, {"list": ident, "kind": "source_link"})


class _ExtractionLog:
    problem = None

    def debug(self, *_args):
        pass

    def warning(self, message):
        text = str(message).lower()
        if any(
            word in text
            for word in ("incomplete", "continuation", "giving up", "unable to download")
        ):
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
    return CourseEpisode(
        position=position,
        id=vid,
        title=title,
        available=reason is None,
        unavailable_reason=reason,
        duplicate_of=duplicate,
    )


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
        snapshot.reason = snapshot.reason or (
            "total_unknown" if snapshot.items else "source_unavailable"
        )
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

        options = {
            "extract_flat": True,
            "skip_download": True,
            "ignoreconfig": True,
            "quiet": True,
            "cachedir": False,
            "socket_timeout": 15,
            "retries": 1,
            "extractor_retries": 1,
            "logger": log,
            **application_http_options(url),
        }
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
    return _load_directory(root, ident, refresh, _fetch, require_prefix=True)


def _prefer_previous(old, fresh, *, require_prefix):
    if old.complete:
        return True
    if len(old.items) <= len(fresh.items):
        return False
    # Bilibili keeps the longer part list. For a playlist, a changed prefix
    # can mean the author reordered the entries.
    return not require_prefix or all(
        a.id == b.id for a, b in zip(old.items, fresh.items, strict=False)
    )


def _load_directory(root, ident, refresh, fetch, *, require_prefix):
    path = root / f"list-{ident}.json"
    with _lock_for(path) as (access, updated):
        old, metadata = _stored(path)
        # Use wall time only for cache age. Consecutive clicks can have the
        # same timestamp, and a clock adjustment must not block a manual retry.
        if (
            old is not None
            and metadata.get("version") == _CACHE_VERSION
            and (not refresh or updated)
        ):
            now = time.time()
            attempted = metadata.get("failed_at")
            if type(attempted) in (int, float) and (updated or now - attempted < _PARTIAL_TTL):
                reason = metadata.get("failure_reason")
                if reason in {
                    "source_unavailable",
                    "pagination_interrupted",
                    "hidden_entries",
                    "count_mismatch",
                    "total_unknown",
                }:
                    return old.model_copy(update={"reason": reason}), True
            ttl = _COMPLETE_TTL if old.complete else _PARTIAL_TTL
            if attempted is None and (updated or now - old.checked < ttl):
                return old, False

        fresh = fetch(ident)
        fresh.checked = time.time()
        if (
            old is not None
            and not fresh.complete
            and _prefer_previous(old, fresh, require_prefix=require_prefix)
        ):
            payload = {
                **old.model_dump(),
                "failed_at": fresh.checked,
                "failure_reason": fresh.reason,
            }
            result = old.model_copy(update={"reason": fresh.reason}), True
        else:
            payload = fresh.model_dump()
            result = fresh, False
        atomic_write_json(path, {**payload, "version": _CACHE_VERSION})
        access.revision += 1
        return result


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


def _bilibili_snapshot_from_pages(
    bvid: str, title: str, pages: list[dict[str, object]]
) -> CourseSnapshot:
    snapshot = CourseSnapshot(
        id=bvid, title=sanitize_stt_transcript_text(title) or bvid, checked=time.time()
    )
    valid_pages: list[tuple[int, str]] = []
    for idx, row in enumerate(pages, start=1):
        if not isinstance(row, dict):
            continue
        raw_page = row.get("page")
        page_num = (
            int(raw_page)
            if isinstance(raw_page, int) and not isinstance(raw_page, bool) and raw_page >= 1
            else idx
        )
        raw_part = str(row.get("part") or row.get("title") or "").strip()
        clean_part = sanitize_stt_transcript_text(raw_part) or f"P{page_num}"
        valid_pages.append((page_num, clean_part))
    valid_pages.sort(key=lambda item: item[0])
    seen: set[int] = set()
    for page_num, part_title in valid_pages:
        if page_num in seen:
            continue
        seen.add(page_num)
        snapshot.items.append(
            CourseEpisode(
                position=page_num,
                id=bilibili_episode_id(bvid, page_num),
                title=part_title,
                available=True,
                unavailable_reason=None,
                duplicate_of=None,
            )
        )
    snapshot.expected = len(snapshot.items)
    snapshot.complete = bool(snapshot.items)
    if not snapshot.items:
        snapshot.reason = "source_unavailable"
    return snapshot


def _fetch_bilibili_pages(bvid: str) -> CourseSnapshot:
    snapshot = CourseSnapshot(id=bvid, checked=time.time())
    if not _BVID.fullmatch(bvid):
        snapshot.reason = "source_unavailable"
        return snapshot
    api_url = f"https://api.bilibili.com/x/player/pagelist?bvid={bvid}"
    try:
        import httpx

        http_opts = application_http_options(api_url)
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Referer": f"https://www.bilibili.com/video/{bvid}/",
        }
        client_kwargs: dict[str, object] = {"timeout": 10.0, "headers": headers}
        proxy = http_opts.get("proxy")
        if isinstance(proxy, str) and proxy:
            client_kwargs["proxy"] = proxy
        with httpx.Client(**client_kwargs) as client:
            resp = client.get(api_url)
            resp.raise_for_status()
            payload = resp.json()
        if (
            isinstance(payload, dict)
            and payload.get("code") == 0
            and isinstance(payload.get("data"), list)
        ):
            return _bilibili_snapshot_from_pages(bvid, bvid, payload["data"])
    except Exception:
        pass
    snapshot.reason = "source_unavailable"
    return snapshot


def _load_bilibili(root, bvid: str, refresh: bool):
    return _load_directory(root, bvid, refresh, _fetch_bilibili_pages, require_prefix=False)


def bilibili_catalog(
    store,
    source_or_bvid: str,
    *,
    part: int | None = None,
    selected: str = "",
    refresh: bool = False,
):
    """Resolve a Bilibili video (`?p=N`) into its ordered multi-P episode catalog."""
    parsed = bilibili_video_parts(selected) if selected else bilibili_video_parts(source_or_bvid)
    if parsed is None:
        raise ReadingError("invalid_playlist" if selected else "invalid_video")
    bvid, parsed_part = parsed
    active_part = part if isinstance(part, int) and 1 <= part <= 999 else parsed_part
    episode_id = bilibili_episode_id(bvid, active_part)
    root = directory(store)
    snapshot, stale = _load_bilibili(root, bvid, refresh)
    member = any(row.id == episode_id or row.position == active_part for row in snapshot.items)
    if stale:
        status = "stale"
    elif snapshot.complete:
        status = "complete"
    elif snapshot.items:
        status = "partial"
    else:
        status = "unavailable"
    return {
        **snapshot.model_dump(),
        "source": "selected" if selected else "source_link",
        "status": status,
        "received": len(snapshot.items),
        "stale": stale,
        "membership_confirmed": member,
        "candidates": [],
    }


def catalog(store, video, selected="", refresh=False):
    if isinstance(video, str):
        bili = bilibili_video_parts(video)
        if bili is not None:
            return bilibili_catalog(store, video, selected=selected, refresh=refresh)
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
                return {
                    **CourseSnapshot(id="").model_dump(),
                    "status": "ambiguous" if choices else "needs_playlist",
                    "source": "none",
                    "received": 0,
                    "membership_confirmed": False,
                    "stale": False,
                    "candidates": [choice.model_dump() for choice in choices],
                }
            ident = choices[0].id
            source = (
                "known_course"
                if video in _MIT_LINEAR_ALGEBRA and ident == "PL49CF3715CB9EF31D"
                else "cached_membership"
            )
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
        return {
            **snapshot.model_dump(),
            "source": source,
            "status": status,
            "received": len(snapshot.items),
            "stale": stale,
            "membership_confirmed": member,
            "candidates": [],
        }
