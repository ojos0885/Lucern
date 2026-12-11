"""RAG pipeline factory (Batch D: converged to Native Hybrid + PageIndex OSS).

Selects a KB's index/retrieve engine by provider name. Two pipelines ship:

* ``native`` (default, legacy alias ``llamaindex``) — native zero-dependency vector + SQLite FTS5 hybrid retrieval.
* ``pageindex-oss``       — local, chunkless and vectorless PDF indexing using the active chat LLM.

Legacy / retired provider strings (``graphrag``, ``lightrag``, ``lightrag-server``,
``ima``, ``weknora``, ``kiwix``, ``pageindex``) smoothly fall back to ``native``
so existing KB metadata never crashes on startup or query.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

NATIVE_PROVIDER = "native"
LEGACY_LLAMAINDEX_PROVIDER = "llamaindex"
DEFAULT_PROVIDER = NATIVE_PROVIDER
PAGEINDEX_OSS_PROVIDER = "pageindex-oss"

# Legacy provider constants preserved for compatibility / migration detection.
PAGEINDEX_PROVIDER = "pageindex"
GRAPHRAG_PROVIDER = "graphrag"
LIGHTRAG_PROVIDER = "lightrag"
LIGHTRAG_SERVER_PROVIDER = "lightrag-server"
IMA_PROVIDER = "ima"
WEKNORA_PROVIDER = "weknora"
KIWIX_PROVIDER = "kiwix"

RETIRED_PROVIDERS = frozenset(
    {
        PAGEINDEX_PROVIDER,
        GRAPHRAG_PROVIDER,
        LIGHTRAG_PROVIDER,
        LIGHTRAG_SERVER_PROVIDER,
        IMA_PROVIDER,
        WEKNORA_PROVIDER,
        KIWIX_PROVIDER,
    }
)

# Active providers the factory can instantiate.
KNOWN_PROVIDERS = frozenset(
    {
        NATIVE_PROVIDER,
        PAGEINDEX_OSS_PROVIDER,
    }
)

COMPATIBLE_NATIVE_PROVIDERS = frozenset(
    {
        NATIVE_PROVIDER,
        LEGACY_LLAMAINDEX_PROVIDER,
    }
)

# Cached pipeline instances keyed by (kb_base_dir, provider).
_PIPELINE_CACHE: Dict[Tuple[Optional[str], str], Any] = {}


def normalize_provider_name(name: Optional[str] = None) -> str:
    """Return an active provider name, smoothly falling back to ``native``.

    Legacy ``llamaindex`` and retired or unknown provider strings collapse to
    ``native`` so existing KB records stay queryable without re-indexing.
    """
    candidate = (name or "").strip().lower()
    if candidate in COMPATIBLE_NATIVE_PROVIDERS:
        return NATIVE_PROVIDER
    return candidate if candidate in KNOWN_PROVIDERS else DEFAULT_PROVIDER


def retired_provider_notice(name: Optional[str] = None) -> Optional[str]:
    """Return a human-readable fallback notice when ``name`` names a retired engine."""
    candidate = (name or "").strip().lower()
    if candidate in RETIRED_PROVIDERS:
        return (
            f"RAG provider '{candidate}' has been retired; falling back to "
            f"'{DEFAULT_PROVIDER}'. Re-indexing this knowledge base is recommended."
        )
    return None


def provider_uses_embedding_versions(provider: Optional[str]) -> bool:
    """Whether this provider's index versions are keyed by embedding signature."""
    return normalize_provider_name(provider) == DEFAULT_PROVIDER


def version_matches_provider(entry: dict[str, Any], provider: Optional[str]) -> bool:
    """Return True when a version-list entry belongs to ``provider``."""
    resolved = normalize_provider_name(provider)
    entry_provider = str(entry.get("provider") or "").strip().lower()
    signature = str(entry.get("signature") or "").strip().lower()

    if resolved == DEFAULT_PROVIDER:
        return entry_provider in {
            "",
            DEFAULT_PROVIDER,
            NATIVE_PROVIDER,
            LEGACY_LLAMAINDEX_PROVIDER,
        } and signature not in ({PAGEINDEX_OSS_PROVIDER} | RETIRED_PROVIDERS)

    return entry_provider == resolved or signature == resolved


def has_ready_provider_index(kb_dir: str | Path, provider: Optional[str]) -> bool:
    """Return whether ``kb_dir`` has a ready index for ``provider``."""
    from .index_probe import has_ready_provider_index as _has_ready_provider_index

    return _has_ready_provider_index(kb_dir, provider)


def version_has_provider_output(entry: dict[str, Any], provider: Optional[str]) -> bool:
    """Return True when a version entry is ready and has real provider output."""
    from .index_probe import inspect_provider_version

    return inspect_provider_version(entry, provider).ready


def provider_failure_summary(
    kb_dir: str | Path,
    provider: Optional[str],
    *,
    limit: int = 3,
) -> str:
    """Return a short provider-specific failure summary, when available."""
    from .index_probe import provider_failure_summary as _provider_failure_summary

    return _provider_failure_summary(kb_dir, provider, limit=limit)


def _build_pipeline(provider: str, kb_base_dir: Optional[str], **kwargs: Any):
    if provider == PAGEINDEX_OSS_PROVIDER:
        from .pipelines.pageindex.pipeline import PageIndexPipeline

        if kb_base_dir is not None:
            kwargs.setdefault("kb_base_dir", kb_base_dir)
        return PageIndexPipeline(provider=PAGEINDEX_OSS_PROVIDER, **kwargs)

    from .pipelines.native.pipeline import NativeRagPipeline

    if kb_base_dir is not None:
        kwargs.setdefault("kb_base_dir", kb_base_dir)
    return NativeRagPipeline(**kwargs)


def get_pipeline(
    name: str = DEFAULT_PROVIDER,
    kb_base_dir: Optional[str] = None,
    **kwargs: Any,
):
    """Return a pipeline instance for ``name`` (cached when no custom kwargs)."""
    provider = normalize_provider_name(name)

    if kwargs:
        return _build_pipeline(provider, kb_base_dir, **kwargs)

    cache_key = (kb_base_dir, provider)
    if cache_key not in _PIPELINE_CACHE:
        _PIPELINE_CACHE[cache_key] = _build_pipeline(provider, kb_base_dir)
    return _PIPELINE_CACHE[cache_key]


def list_pipelines() -> List[Dict[str, Any]]:
    """Describe the available pipelines for the UI provider picker."""
    return [
        {
            "id": DEFAULT_PROVIDER,
            "name": "Native Hybrid",
            "description": "Native zero-dependency vector + SQLite FTS5 hybrid retrieval. Works out of the box.",
            "configured": True,
            "requires_api_key": False,
        },
        {
            "id": PAGEINDEX_OSS_PROVIDER,
            "name": "PageIndex OSS",
            "description": "Browse and search document outlines and cited passages in the local document library.",
            "configured": True,
            "requires_api_key": False,
        },
    ]


__all__ = [
    "DEFAULT_PROVIDER",
    "NATIVE_PROVIDER",
    "LEGACY_LLAMAINDEX_PROVIDER",
    "COMPATIBLE_NATIVE_PROVIDERS",
    "PAGEINDEX_PROVIDER",
    "PAGEINDEX_OSS_PROVIDER",
    "GRAPHRAG_PROVIDER",
    "LIGHTRAG_PROVIDER",
    "LIGHTRAG_SERVER_PROVIDER",
    "IMA_PROVIDER",
    "WEKNORA_PROVIDER",
    "KIWIX_PROVIDER",
    "RETIRED_PROVIDERS",
    "KNOWN_PROVIDERS",
    "get_pipeline",
    "has_ready_provider_index",
    "list_pipelines",
    "normalize_provider_name",
    "provider_failure_summary",
    "provider_uses_embedding_versions",
    "retired_provider_notice",
    "version_has_provider_output",
    "version_matches_provider",
]
