"""Configuration helpers for DeepTutor's native hybrid RAG pipeline."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import os
from pathlib import Path
import sys
import threading
from typing import Any

from deeptutor.services import config as _services_config
from deeptutor.services.config import runtime_settings as _runtime_settings_mod

VECTOR_PROFILE = "vector"
HYBRID_PROFILE = "hybrid"
SUPPORTED_RETRIEVAL_PROFILES = {VECTOR_PROFILE, HYBRID_PROFILE}
FLAT_VECTOR_INDEX = "flat"
HNSW_VECTOR_INDEX = "hnsw"
SUPPORTED_VECTOR_INDEX_TYPES = {FLAT_VECTOR_INDEX, HNSW_VECTOR_INDEX}
VISUAL_ON_HIT_AUTO = "auto"
VISUAL_ON_HIT_ALWAYS = "always"
VISUAL_ON_HIT_OFF = "off"
SUPPORTED_VISUAL_ON_HIT_MODES = {
    VISUAL_ON_HIT_AUTO,
    VISUAL_ON_HIT_ALWAYS,
    VISUAL_ON_HIT_OFF,
}


def should_show_progress() -> bool:
    """Whether to emit interactive CLI progress bars."""
    return bool(getattr(sys.stdout, "isatty", lambda: False)())


@dataclass(frozen=True)
class RetrievalConfig:
    """Runtime retrieval knobs for the native hybrid RAG pipeline."""

    profile: str = HYBRID_PROFILE
    vector_top_k_multiplier: int = 2
    bm25_top_k_multiplier: int = 2
    fusion_num_queries: int = 1
    reranker_model: str = ""
    reranker_api_url: str = ""
    reranker_api_key: str = ""
    rerank_top_k: int = 20
    visual_on_hit: str = VISUAL_ON_HIT_AUTO

    def candidate_top_k(self, top_k: int, multiplier: int) -> int:
        """Return the number of candidates to ask a child retriever for."""
        requested = max(1, int(top_k))
        return max(requested, requested * max(1, int(multiplier)))

    def rerank_candidate_top_k(self, top_k: int) -> int:
        """Return the first-stage candidate count before optional reranking."""
        requested = max(1, int(top_k))
        if not self.reranker_model:
            return requested
        return max(requested, min(100, max(1, int(self.rerank_top_k))))


@dataclass(frozen=True)
class VectorIndexConfig:
    """Vector index construction knobs for legacy compatibility."""

    type: str = FLAT_VECTOR_INDEX
    hnsw_m: int = 32
    hnsw_ef_construction: int = 200
    hnsw_ef_search: int = 64


def normalize_retrieval_profile(value: str | None) -> str:
    """Return a supported retrieval profile, defaulting to hybrid."""
    profile = (value or "").strip().lower()
    if profile in SUPPORTED_RETRIEVAL_PROFILES:
        return profile
    return HYBRID_PROFILE


def normalize_reranker_model(value: str | None) -> str:
    """Return a bounded reranker model identifier (empty disables rerank)."""
    return (value or "").strip()[:200]


def normalize_reranker_api_url(value: str | None) -> str:
    """Return a validated HTTP(S) reranker endpoint URL, or empty string."""
    from urllib.parse import urlsplit

    raw = (value or "").strip()[:500]
    if not raw:
        return ""
    parts = urlsplit(raw)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return ""
    return raw


def normalize_visual_on_hit(value: str | None) -> str:
    """Return a supported Visual-on-Hit PDF inspection policy, defaulting to auto."""
    mode = (value or "").strip().lower()
    if mode in SUPPORTED_VISUAL_ON_HIT_MODES:
        return mode
    return VISUAL_ON_HIT_AUTO


def normalize_vector_index_type(value: str | None) -> str:
    """Return a supported vector index type, defaulting to exact flat search."""
    index_type = (value or "").strip().lower()
    if index_type in SUPPORTED_VECTOR_INDEX_TYPES:
        return index_type
    return FLAT_VECTOR_INDEX


def retrieval_config_from_env() -> RetrievalConfig:
    """Build retrieval config from environment variables."""
    return RetrievalConfig(
        profile=normalize_retrieval_profile(
            os.getenv("DEEPTUTOR_RAG_RETRIEVAL_PROFILE") or os.getenv("RAG_RETRIEVAL_PROFILE")
        )
    )


_ORIG_LOAD_LLAMAINDEX_SETTINGS = _runtime_settings_mod.load_llamaindex_settings
_ORIG_SVC_LOAD_LLAMAINDEX = _runtime_settings_mod.RuntimeSettingsService.load_llamaindex
_ORIG_GET_RUNTIME_SETTINGS_SERVICE = _runtime_settings_mod.get_runtime_settings_service

_RUNTIME_SETTINGS_CACHE_LOCK = threading.RLock()
_RUNTIME_SETTINGS_LOAD_LOCK = threading.RLock()
_RUNTIME_SETTINGS_CACHE: OrderedDict[tuple[Any, ...], dict[str, Any]] = OrderedDict()
_RUNTIME_SETTINGS_CACHE_MAXSIZE = 16


def clear_retrieval_config_cache() -> None:
    """Clear the stat-validated runtime settings cache."""
    with _RUNTIME_SETTINGS_CACHE_LOCK:
        _RUNTIME_SETTINGS_CACHE.clear()


def _runtime_settings_cache_key(svc: Any, path: Path) -> tuple[Any, ...]:
    try:
        st = path.stat()
        stat_token = (True, st.st_ino, st.st_mtime_ns, st.st_size)
    except OSError:
        stat_token = (False, 0, 0, 0)
    return (
        str(path.resolve()),
        stat_token,
        os.environ.get("DEEPTUTOR_RAG_RETRIEVAL_PROFILE", ""),
        os.environ.get("RAG_RETRIEVAL_PROFILE", ""),
        os.environ.get("DEEPTUTOR_RERANK_API_URL", ""),
        os.environ.get("DEEPTUTOR_RERANK_API_KEY", ""),
        os.environ.get(_runtime_settings_mod.IGNORE_PROCESS_OVERRIDES_ENV, ""),
        svc._settings_derived_keys,
        frozenset(svc._external_process_keys),
        tuple(sorted(svc._internal_exported_values.items())),
    )


def _get_cached_runtime_settings(cache_key: tuple[Any, ...]) -> dict[str, Any] | None:
    with _RUNTIME_SETTINGS_CACHE_LOCK:
        cached = _RUNTIME_SETTINGS_CACHE.get(cache_key)
        if cached is not None:
            _RUNTIME_SETTINGS_CACHE.move_to_end(cache_key)
            return dict(cached)
    return None


def _store_cached_runtime_settings(cache_key: tuple[Any, ...], payload: dict[str, Any]) -> None:
    with _RUNTIME_SETTINGS_CACHE_LOCK:
        _RUNTIME_SETTINGS_CACHE[cache_key] = dict(payload)
        _RUNTIME_SETTINGS_CACHE.move_to_end(cache_key)
        while len(_RUNTIME_SETTINGS_CACHE) > _RUNTIME_SETTINGS_CACHE_MAXSIZE:
            _RUNTIME_SETTINGS_CACHE.popitem(last=False)


def _load_runtime_settings() -> dict:
    """Load the persisted engine settings (env overrides applied)."""
    load_fn = _services_config.load_llamaindex_settings
    if (
        load_fn is not _ORIG_LOAD_LLAMAINDEX_SETTINGS
        or _runtime_settings_mod.load_llamaindex_settings is not _ORIG_LOAD_LLAMAINDEX_SETTINGS
        or _runtime_settings_mod.RuntimeSettingsService.load_llamaindex
        is not _ORIG_SVC_LOAD_LLAMAINDEX
        or _runtime_settings_mod.get_runtime_settings_service
        is not _ORIG_GET_RUNTIME_SETTINGS_SERVICE
        or _services_config.get_runtime_settings_service is not _ORIG_GET_RUNTIME_SETTINGS_SERVICE
    ):
        return load_fn()

    svc = _ORIG_GET_RUNTIME_SETTINGS_SERVICE()
    if svc.process_env is not os.environ:
        return load_fn()

    path = svc.path_for("llamaindex")
    cache_key = _runtime_settings_cache_key(svc, path)
    cached = _get_cached_runtime_settings(cache_key)
    if cached is not None:
        return cached

    with _RUNTIME_SETTINGS_LOAD_LOCK:
        cache_key = _runtime_settings_cache_key(svc, path)
        cached = _get_cached_runtime_settings(cache_key)
        if cached is not None:
            return cached

        payload = load_fn()
        after_key = _runtime_settings_cache_key(svc, path)
        if isinstance(payload, dict):
            _store_cached_runtime_settings(after_key, payload)
        return payload


def retrieval_config_from_settings() -> RetrievalConfig:
    """Build retrieval config from persisted engine settings."""
    try:
        settings = _load_runtime_settings()
    except Exception:
        return RetrievalConfig()
    return RetrievalConfig(
        profile=normalize_retrieval_profile(settings.get("retrieval_profile")),
        vector_top_k_multiplier=int(settings.get("vector_top_k_multiplier", 2) or 2),
        bm25_top_k_multiplier=int(settings.get("bm25_top_k_multiplier", 2) or 2),
        reranker_model=normalize_reranker_model(settings.get("reranker_model")),
        reranker_api_url=normalize_reranker_api_url(settings.get("reranker_api_url")),
        reranker_api_key=str(settings.get("reranker_api_key") or "").strip()[:400],
        rerank_top_k=int(settings.get("rerank_top_k", 20) or 20),
        visual_on_hit=normalize_visual_on_hit(settings.get("visual_on_hit")),
    )


def visual_on_hit_mode() -> str:
    """Return the configured Visual-on-Hit PDF inspection mode ('auto' | 'always' | 'off')."""
    try:
        return normalize_visual_on_hit(_load_runtime_settings().get("visual_on_hit"))
    except Exception:
        return VISUAL_ON_HIT_AUTO


def vector_index_config_from_settings() -> VectorIndexConfig:
    """Build vector index settings, retaining the exact flat default."""
    try:
        settings = _load_runtime_settings()
    except Exception:
        return VectorIndexConfig()
    return VectorIndexConfig(
        type=normalize_vector_index_type(settings.get("vector_index_type")),
        hnsw_m=int(settings.get("hnsw_m", 32) or 32),
        hnsw_ef_construction=int(settings.get("hnsw_ef_construction", 200) or 200),
        hnsw_ef_search=int(settings.get("hnsw_ef_search", 64) or 64),
    )


def default_top_k() -> int:
    """The configured default number of chunks a retrieval returns."""
    try:
        return int(_load_runtime_settings().get("top_k", 5) or 5)
    except Exception:
        return 5


def chunk_geometry() -> tuple[int, int]:
    """The configured ``(chunk_size, chunk_overlap)`` for indexing."""
    try:
        settings = _load_runtime_settings()
        chunk_size = settings.get("chunk_size", 512)
        chunk_overlap = settings.get("chunk_overlap", 50)
        return int(chunk_size if chunk_size is not None else 512), int(
            chunk_overlap if chunk_overlap is not None else 50
        )
    except Exception:
        return 512, 50


def image_description_batch_size() -> int:
    """Opt-in images per caption request; one preserves legacy calls."""
    try:
        return min(8, max(1, int(_load_runtime_settings().get("image_description_batch_size", 1))))
    except (TypeError, ValueError):
        return 1


def image_description_limits() -> tuple[int, float]:
    """Return the configured vision-call concurrency and per-image timeout."""
    try:
        settings = _load_runtime_settings()
        concurrency = int(settings.get("image_description_concurrency", 4) or 4)
        timeout_seconds = float(settings.get("image_description_timeout_seconds", 60) or 60)
        return min(16, max(1, concurrency)), min(600.0, max(5.0, timeout_seconds))
    except Exception:
        return 4, 60.0


__all__ = [
    "HYBRID_PROFILE",
    "RetrievalConfig",
    "SUPPORTED_RETRIEVAL_PROFILES",
    "SUPPORTED_VECTOR_INDEX_TYPES",
    "SUPPORTED_VISUAL_ON_HIT_MODES",
    "VECTOR_PROFILE",
    "VectorIndexConfig",
    "FLAT_VECTOR_INDEX",
    "HNSW_VECTOR_INDEX",
    "VISUAL_ON_HIT_AUTO",
    "VISUAL_ON_HIT_ALWAYS",
    "VISUAL_ON_HIT_OFF",
    "chunk_geometry",
    "clear_retrieval_config_cache",
    "default_top_k",
    "image_description_limits",
    "image_description_batch_size",
    "normalize_retrieval_profile",
    "normalize_reranker_api_url",
    "normalize_reranker_model",
    "normalize_vector_index_type",
    "normalize_visual_on_hit",
    "retrieval_config_from_env",
    "retrieval_config_from_settings",
    "should_show_progress",
    "vector_index_config_from_settings",
    "visual_on_hit_mode",
]
