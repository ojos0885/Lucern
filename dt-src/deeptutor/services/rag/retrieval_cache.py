"""Multi-user isolated read-only LRU cache for hot-book retrieval sources.

Iron rule:
    ONLY caches read-only ``sources`` (never learner-private ``notes`` /
    annotations). Cache keys always include ``owner_id`` and exact
    ``(doc_id, active_rev)`` tuples so cross-user leakage is impossible and any
    page repair / document revision bump invalidates automatically.
"""

from __future__ import annotations

from collections import OrderedDict
import copy
import re
from pathlib import Path
import threading
import time
from typing import Any, Callable, Iterable

DEFAULT_CACHE_MAXSIZE = 256
DEFAULT_CACHE_TTL_SECONDS = 300.0

RetrievalCacheKey = tuple[
    str,
    str,
    frozenset[str],
    frozenset[tuple[str, int]],
    tuple[Any, ...],
    str,
    str,
]


def normalize_cache_query(query: str) -> str:
    """Normalize plain prose only. Keep exact phrases, operators and qualifiers."""
    raw = (query or "").strip()
    prose = raw[:-1].rstrip() if raw.endswith(("?", "？")) else raw
    if not re.fullmatch(r"[^\W\d_]+(?:\s+[^\W\d_]+)*", prose):
        return raw
    return " ".join(prose.split()).casefold()


def resolve_cache_owner_id() -> str | None:
    """Return the active account scope, or ``None`` if unauthenticated."""
    try:
        from deeptutor.multi_user.context import current_account_id

        return str(current_account_id())
    except PermissionError:
        return None
    except Exception:
        return None


class HotBookRetrievalCache:
    """Thread-safe bounded TTL LRU cache storing ONLY read-only ``sources``."""

    def __init__(
        self,
        *,
        maxsize: int = DEFAULT_CACHE_MAXSIZE,
        ttl: float = DEFAULT_CACHE_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.maxsize = max(1, int(maxsize))
        self.ttl = max(0.0, float(ttl))
        self._clock = clock
        self._lock = threading.RLock()
        self._entries: OrderedDict[RetrievalCacheKey, tuple[float, int, list[dict[str, Any]]]] = (
            OrderedDict()
        )

    @staticmethod
    def build_key(
        *,
        owner_id: str,
        hub_root: Path | str,
        kb_ids: Iterable[str],
        doc_revs: Iterable[tuple[str, int]],
        scope_key: tuple[Any, ...],
        mode: str,
        query: str,
    ) -> RetrievalCacheKey:
        return (
            str(owner_id),
            str(Path(hub_root).resolve()),
            frozenset(str(kb) for kb in kb_ids),
            frozenset((str(doc_id), int(rev)) for doc_id, rev in doc_revs),
            tuple(scope_key),
            str(mode or "auto"),
            normalize_cache_query(query),
        )

    def get(self, key: RetrievalCacheKey) -> tuple[int, list[dict[str, Any]]] | None:
        now = self._clock()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            expires_at, stage, sources = entry
            if now >= expires_at:
                self._entries.pop(key, None)
                return None
            self._entries.move_to_end(key)
            return int(stage), copy.deepcopy(sources)

    def put(
        self,
        key: RetrievalCacheKey,
        *,
        stage: int,
        sources: list[dict[str, Any]],
    ) -> None:
        # Enforce iron rule: sanitize to source dicts only (never annotations/notes).
        safe_sources = [
            copy.deepcopy(dict(src))
            for src in (sources or [])
            if isinstance(src, dict)
        ]
        expires_at = self._clock() + self.ttl
        with self._lock:
            self._entries[key] = (expires_at, int(stage), safe_sources)
            self._entries.move_to_end(key)
            while len(self._entries) > self.maxsize:
                self._entries.popitem(last=False)

    def invalidate(
        self,
        *,
        owner_id: str | None = None,
        hub_root: Path | str | None = None,
    ) -> int:
        resolved_root = str(Path(hub_root).resolve()) if hub_root is not None else None
        with self._lock:
            to_remove = [
                k
                for k in self._entries
                if (owner_id is None or k[0] == str(owner_id))
                and (resolved_root is None or k[1] == resolved_root)
            ]
            for k in to_remove:
                self._entries.pop(k, None)
            return len(to_remove)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)


_DEFAULT_CACHE = HotBookRetrievalCache()


def get_hot_book_retrieval_cache() -> HotBookRetrievalCache:
    return _DEFAULT_CACHE


__all__ = [
    "DEFAULT_CACHE_MAXSIZE",
    "DEFAULT_CACHE_TTL_SECONDS",
    "HotBookRetrievalCache",
    "RetrievalCacheKey",
    "get_hot_book_retrieval_cache",
    "normalize_cache_query",
    "resolve_cache_owner_id",
]
