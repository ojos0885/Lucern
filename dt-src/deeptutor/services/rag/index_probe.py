"""Provider-owned index readiness probes.

DeepTutor owns KB lifecycle/status, but each RAG provider owns the shape of its
persisted index. This module is the narrow read-only seam between those worlds:
callers ask "is this provider index really queryable?" and get a structured
answer without knowing provider-specific filenames.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
import json
from pathlib import Path
from typing import Any

from deeptutor.services.rag.factory import (
    DEFAULT_PROVIDER,
    PAGEINDEX_OSS_PROVIDER,
    normalize_provider_name,
    version_matches_provider,
)

_NATIVE_RECEIPT = "doc-ir-index.json"


@dataclass(frozen=True)
class ProviderIndexProbe:
    """Read-only verdict for one provider storage directory."""

    provider: str
    storage_dir: str | None
    ready: bool
    failure_summary: str = ""
    doc_count: int | None = None
    diagnostics: dict[str, Any] = field(default_factory=dict)


def inspect_provider_index(
    provider: str | None, storage_dir: str | Path | None
) -> ProviderIndexProbe:
    """Inspect one provider storage directory using real provider artifacts."""
    resolved = normalize_provider_name(provider)
    path = Path(storage_dir) if storage_dir is not None else None
    if path is None:
        return ProviderIndexProbe(resolved, None, False, "No storage path recorded.")
    if path.name == _NATIVE_RECEIPT:
        from deeptutor.services.doc_hub.ingest import read_publication

        publication = read_publication(path.parent)
        documents = publication.documents
        return ProviderIndexProbe(
            resolved,
            str(path),
            bool(documents),
            "" if documents else "No published documents in the document index.",
            doc_count=len(documents),
            diagnostics={"mode": "document_ir", "receipt_state": publication.state},
        )
    if resolved == PAGEINDEX_OSS_PROVIDER:
        return _inspect_pageindex(path, resolved)
    return _inspect_llamaindex(path)


def inspect_provider_version(entry: dict[str, Any], provider: str | None) -> ProviderIndexProbe:
    """Inspect a version-list entry for ``provider``."""
    resolved = normalize_provider_name(provider)
    storage_path = entry.get("storage_path")
    if not storage_path:
        return ProviderIndexProbe(resolved, None, False, "No storage path recorded.")
    if not version_matches_provider(entry, resolved):
        return ProviderIndexProbe(
            resolved,
            str(storage_path),
            False,
            diagnostics={
                "version_provider": entry.get("provider"),
                "version_signature": entry.get("signature"),
                "provider_mismatch": True,
            },
        )
    return inspect_provider_index(resolved, Path(str(storage_path)))


def inspect_kb_versions(kb_dir: str | Path, provider: str | None) -> list[dict[str, Any]]:
    """Return version entries annotated with provider-probe readiness."""
    from deeptutor.services.rag.index_versioning import list_kb_versions

    root = Path(kb_dir)
    entries = list_kb_versions(root)
    receipt = root / _NATIVE_RECEIPT
    try:
        modified = receipt.stat().st_mtime
    except OSError:
        from deeptutor.services.doc_hub.ingest import read_publication

        modified = 0 if read_publication(root).state == "damaged" else None
    if modified is not None:
        timestamp = datetime.fromtimestamp(modified, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        entries.append(
            {
                "version": receipt.name,
                "signature": "lucern.doc-ir.v1",
                "provider": normalize_provider_name(provider),
                "storage_path": str(receipt),
                "version_path": str(receipt),
                "layout": "document_ir",
                "created_at": timestamp,
            }
        )
        entries.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
    versions: list[dict[str, Any]] = []
    for entry in entries:
        adjusted = dict(entry)
        probe = inspect_provider_version(adjusted, provider)
        adjusted["ready"] = probe.ready
        if probe.failure_summary:
            adjusted["failure_summary"] = probe.failure_summary
        if probe.doc_count is not None:
            adjusted["doc_count"] = probe.doc_count
        if probe.diagnostics:
            adjusted["probe_diagnostics"] = probe.diagnostics
        versions.append(adjusted)
    return versions


def latest_ready_provider_version(
    kb_dir: str | Path, provider: str | None
) -> dict[str, Any] | None:
    """Return the newest provider-ready version, if any."""
    for entry in inspect_kb_versions(kb_dir, provider):
        if entry.get("ready"):
            return entry
    return None


def has_ready_provider_index(kb_dir: str | Path, provider: str | None) -> bool:
    """Return whether ``kb_dir`` has a genuinely ready index for ``provider``."""
    receipt = Path(kb_dir) / _NATIVE_RECEIPT
    if receipt.is_file() and inspect_provider_index(provider, receipt).ready:
        return True
    return latest_ready_provider_version(kb_dir, provider) is not None


def requires_legacy_append(kb_dir: str | Path, provider: str | None) -> bool:
    """Preserve the old corpus until an explicit full-source native rebuild."""
    receipt = Path(kb_dir) / _NATIVE_RECEIPT
    if inspect_provider_index(provider, receipt).ready:
        return False
    for entry in inspect_kb_versions(kb_dir, provider):
        if entry.get("layout") == "document_ir" or not version_matches_provider(entry, provider):
            continue
        if entry["ready"]:
            return True
        directory = Path(entry["storage_path"])
        if (directory / ".building.json").is_file():
            continue
        if normalize_provider_name(provider) == PAGEINDEX_OSS_PROVIDER:
            from deeptutor.services.rag.pipelines.pageindex import storage

            if storage.doc_ids(storage.read_manifest(directory, provider=PAGEINDEX_OSS_PROVIDER)):
                return True
        elif (directory / "docstore.json").is_file():
            # A recoverable old archive must not disappear behind a partial native receipt.
            return True
    return False


def provider_failure_summary(
    kb_dir: str | Path,
    provider: str | None,
    *,
    limit: int = 3,
    versions: list[dict[str, Any]] | None = None,
) -> str:
    """Return the first provider-specific failure summary under ``kb_dir``.

    ``versions`` may carry a pre-computed :func:`inspect_kb_versions` result so
    bulk callers (e.g. ``KnowledgeBaseManager.get_info``) do not rescan and
    re-parse every index version just to collect failure text.

    """
    entries = versions if versions is not None else inspect_kb_versions(kb_dir, provider)
    failures: list[str] = []
    for entry in entries:
        summary = str(entry.get("failure_summary") or "").strip()
        if summary:
            failures.append(summary)
        if len(failures) >= limit:
            break
    return "; ".join(failures[:limit])


def _inspect_llamaindex(storage_dir: Path) -> ProviderIndexProbe:
    diagnostics: dict[str, Any] = {}
    if not storage_dir.is_dir():
        return ProviderIndexProbe(
            DEFAULT_PROVIDER,
            str(storage_dir),
            False,
            "LlamaIndex storage directory does not exist.",
        )

    if (storage_dir / ".building.json").exists():
        meta = _read_json(storage_dir / "meta.json")
        if not meta or meta.get("state") != "published" or not meta.get("readiness_verified"):
            return ProviderIndexProbe(
                DEFAULT_PROVIDER,
                str(storage_dir),
                False,
                "Candidate index has not passed persistence verification.",
            )
    marker = storage_dir / "vector_slab.json"
    if marker.is_file():
        try:
            data = json.loads(marker.read_text(encoding="utf8"))
            sources = data["sources"]
            ready = data["format"] == 1 and bool(sources)
        except (OSError, ValueError, KeyError, TypeError):
            ready = False
            sources = {}
        return ProviderIndexProbe(
            DEFAULT_PROVIDER,
            str(storage_dir),
            ready,
            doc_count=len(sources),
            diagnostics={**diagnostics, "mode": "vector_slab"},
        )
    docstore = storage_dir / "docstore.json"
    index_store = storage_dir / "index_store.json"
    vector_stores = sorted(path.name for path in storage_dir.glob("*vector_store.json"))
    diagnostics["vector_stores"] = vector_stores

    if not docstore.exists():
        return ProviderIndexProbe(
            DEFAULT_PROVIDER,
            str(storage_dir),
            False,
            "Missing LlamaIndex docstore.json.",
            diagnostics=diagnostics,
        )
    if (storage_dir / "lexical_only.json").exists():
        diagnostics["mode"] = "lexical_bm25"
        return ProviderIndexProbe(
            DEFAULT_PROVIDER,
            str(storage_dir),
            True,
            doc_count=_llamaindex_doc_count(docstore),
            diagnostics=diagnostics,
        )
    if not index_store.exists():
        return ProviderIndexProbe(
            DEFAULT_PROVIDER,
            str(storage_dir),
            False,
            "Missing LlamaIndex index_store.json.",
            doc_count=_llamaindex_doc_count(docstore),
            diagnostics=diagnostics,
        )

    return ProviderIndexProbe(
        DEFAULT_PROVIDER,
        str(storage_dir),
        True,
        doc_count=_llamaindex_doc_count(docstore),
        diagnostics=diagnostics,
    )


def _inspect_pageindex(storage_dir: Path, provider: str) -> ProviderIndexProbe:
    from deeptutor.services.rag.pipelines.pageindex import storage

    manifest = storage.read_manifest(storage_dir, provider=provider)
    ids = storage.doc_ids(manifest)
    if not ids:
        return ProviderIndexProbe(
            provider,
            str(storage_dir),
            False,
            "PageIndex manifest has no document ids.",
            doc_count=0,
        )
    if provider == PAGEINDEX_OSS_PROVIDER:
        docs_dir = storage.sdk_storage_path(storage_dir) / "docs"
        missing = [
            doc_id
            for doc_id in ids
            if not all(
                (docs_dir / doc_id / name).is_file()
                for name in ("doc.json", "tree.json", "pages.json")
            )
        ]
        if missing:
            return ProviderIndexProbe(
                provider,
                str(storage_dir),
                False,
                "PageIndex OSS Local Library is missing document artifacts.",
                doc_count=len(ids) - len(missing),
                diagnostics={"missing_doc_ids": missing[:10]},
            )
    return ProviderIndexProbe(
        provider,
        str(storage_dir),
        True,
        doc_count=len(ids),
        diagnostics={"manifest": str(storage.manifest_path(storage_dir))},
    )


# docstore.json holds one entry per chunk/node and can be multi-MB, so parsing
# it is the dominant cost of a LlamaIndex readiness probe. The count only
# changes when the file itself changes, so it is cached keyed on size +
# mtime_ns (same freshness convention as storage._freshness_token).
_DOCSTORE_COUNT_CACHE_SIZE = 128


@lru_cache(maxsize=_DOCSTORE_COUNT_CACHE_SIZE)
def _llamaindex_doc_count_cached(path: str, size: int, mtime_ns: int) -> int | None:
    payload = _read_json(Path(path))
    if not isinstance(payload, dict):
        return None
    data = payload.get("docstore/data")
    return len(data) if isinstance(data, dict) else None


def _llamaindex_doc_count(docstore_path: Path) -> int | None:
    try:
        stat = docstore_path.stat()
    except OSError:
        return None
    return _llamaindex_doc_count_cached(str(docstore_path), stat.st_size, stat.st_mtime_ns)


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
        return payload if isinstance(payload, dict) else None
    except Exception:
        return None


__all__ = [
    "ProviderIndexProbe",
    "inspect_provider_index",
    "inspect_provider_version",
    "inspect_kb_versions",
    "latest_ready_provider_version",
    "has_ready_provider_index",
    "provider_failure_summary",
]
