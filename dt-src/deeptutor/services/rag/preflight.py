"""Per-engine environment preflight checks (LlamaIndex + PageIndex OSS)."""

from __future__ import annotations

from contextlib import closing
import sqlite3
import sys
from typing import Any

from deeptutor.services.storage.sqlite_conn import connect_sqlite

from .factory import (
    DEFAULT_PROVIDER,
    PAGEINDEX_OSS_PROVIDER,
    normalize_provider_name,
)

_RETRIEVERS_MODULE = "deeptutor.services.rag.pipelines.native.retrievers"


def _check(key: str, label: str, ok: bool, detail: str = "", *, optional: bool = False) -> dict:
    return {"key": key, "label": label, "ok": bool(ok), "detail": detail, "optional": optional}


def _active_embedding() -> tuple[str | None, int]:
    """Return ``(model, dim)`` for the active embedding model, or ``(None, 0)``."""
    try:
        from deeptutor.services.embedding import get_embedding_config

        cfg = get_embedding_config()
        return getattr(cfg, "model", None), int(getattr(cfg, "dim", 0) or 0)
    except Exception:
        return None, 0


def probe_bm25_available() -> bool:
    """Check BM25/FTS5 availability without eagerly importing ``retrievers.py``.

    Importing ``retrievers.py`` pulls in NumPy and spins up module-level thread
    pools; probing SQLite FTS5 directly keeps KB modal/preflight probes fast and
    free of retriever preloads while still honoring already-imported modules.
    """
    loaded = sys.modules.get(_RETRIEVERS_MODULE)
    if loaded is not None:
        importer = getattr(loaded, "_import_bm25_retriever", None)
        if callable(importer):
            return importer() is not None
    try:
        with closing(connect_sqlite(":memory:", wal=False, pooled=False)) as db:
            db.execute("CREATE VIRTUAL TABLE _bm25_probe USING fts5(text)")
        return True
    except sqlite3.Error:
        return False


def _llamaindex_preflight() -> dict:
    emb_model, emb_dim = _active_embedding()
    checks = [
        _check(
            "embedding",
            "Active embedding model",
            bool(emb_model) and emb_dim > 0,
            f"{emb_model} · {emb_dim}d" if emb_model else "Configure one in the model catalog.",
        )
    ]
    try:
        bm25_ok = probe_bm25_available()
    except Exception:
        bm25_ok = False
    checks.append(
        _check(
            "bm25",
            "BM25 hybrid retrieval",
            bm25_ok,
            "Installed." if bm25_ok else "Not installed — hybrid falls back to vector-only.",
            optional=True,
        )
    )
    return _finalize(checks)


def _pageindex_oss_preflight() -> dict:
    try:
        with closing(connect_sqlite(":memory:", wal=False, pooled=False)) as db:
            db.execute("CREATE VIRTUAL TABLE probe USING fts5(text)")
        return _finalize([_check("document_ir", "Local document index", True)])
    except sqlite3.Error as exc:
        return _finalize([_check("document_ir", "Local document index", False, str(exc))])


def _finalize(checks: list[dict]) -> dict:
    ok = all(c["ok"] for c in checks if not c["optional"])
    return {"ok": ok, "checks": checks}


_PREFLIGHTS = {
    DEFAULT_PROVIDER: _llamaindex_preflight,
    PAGEINDEX_OSS_PROVIDER: _pageindex_oss_preflight,
}


def engine_preflight(provider: str) -> dict[str, Any]:
    """Run the requirement checks for ``provider`` and return the report."""
    return _PREFLIGHTS[normalize_provider_name(provider)]()


__all__ = ["engine_preflight", "probe_bm25_available"]
