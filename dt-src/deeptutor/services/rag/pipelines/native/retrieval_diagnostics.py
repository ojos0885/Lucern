"""Opt-in retrieval traces containing identities/scores, never source text."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import math
import re
import threading
import time
from typing import Any

from deeptutor.services.rag.chunk_types import BaseRetriever


@dataclass
class RetrievalTrace:
    stages: list[dict[str, Any]] = field(default_factory=list)
    lexical: dict[str, Any] = field(default_factory=dict)
    query_rewrite: bool | None = None
    fusion_num_queries: int | None = None
    _lock: Any = field(default_factory=threading.Lock, repr=False)

    def to_dict(self) -> dict[str, Any]:
        import copy

        with self._lock:
            return {
                "schema_version": 1,
                "query_rewrite": self.query_rewrite,
                "fusion_num_queries": self.fusion_num_queries,
                "stages": copy.deepcopy(self.stages),
                "lexical": copy.deepcopy(self.lexical),
            }


_TRACE: ContextVar[RetrievalTrace | None] = ContextVar("retrieval_trace", default=None)


@contextmanager
def capture_retrieval_trace():
    """Capture one call; the pipeline propagates this context into its worker."""
    trace = RetrievalTrace()
    token = _TRACE.set(trace)
    try:
        yield trace
    finally:
        _TRACE.reset(token)


def record_lexical(*, policy: str, fingerprint: str, state: str) -> None:
    if trace := _TRACE.get():
        with trace._lock:
            trace.lexical.update(policy=policy, fingerprint=fingerprint, state=state)


def record_retrieval_config(num_queries: int) -> None:
    if trace := _TRACE.get():
        with trace._lock:
            trace.fusion_num_queries = num_queries
            trace.query_rewrite = num_queries > 1


def record_stage(stage: str, nodes: list[Any], elapsed: float, *, status: str = "ok") -> None:
    trace = _TRACE.get()
    if trace is None:
        return
    candidates = []
    for rank, hit in enumerate(nodes, 1):
        node = getattr(hit, "node", None)
        metadata = getattr(node, "metadata", None) or {}
        score = getattr(hit, "score", None)
        score = float(score) if isinstance(score, (int, float)) and math.isfinite(score) else None
        page = metadata.get("page_index")
        basis = "unverified_or_missing_physical_page"
        source_digest = metadata.get("source_digest") or metadata.get("source_document_id")
        page_count = metadata.get("page_count")
        if type(page) is int and page >= 0 and (type(page_count) is not int or page < page_count):
            basis = "source_page_index"
        else:
            page = None
            visual_digest = metadata.get("source_document_id")
            physical = metadata.get("page")
            if (
                metadata.get("visual_asset_id")
                and isinstance(visual_digest, str)
                and re.fullmatch(r"[0-9a-f]{64}", visual_digest)
                and type(physical) in {str, int}
                and str(physical).isdigit()
                and int(physical) >= 1
                and (type(page_count) is not int or int(physical) <= page_count)
            ):
                page = int(physical) - 1
                source_digest = visual_digest
                basis = "source_visual_physical_page"
        candidates.append(
            {
                "rank": rank,
                "node_id": str(getattr(node, "node_id", "")),
                "source_digest": source_digest,
                "page_index": page,
                "page_basis": basis,
                "score": score,
            }
        )
    with trace._lock:
        trace.stages.append(
            {
                "stage": stage,
                "elapsed_seconds": elapsed,
                "count": len(nodes),
                "status": status if nodes or status != "ok" else "no_match",
                "candidates": candidates,
            }
        )


class TracedRetriever(BaseRetriever):
    def __init__(self, retriever: Any, stage: str):
        self._inner = retriever
        self._stage = stage
        super().__init__()

    def _retrieve(self, query_bundle):
        started = time.perf_counter()
        try:
            nodes = self._inner.retrieve(query_bundle)
        except BaseException:
            record_stage(self._stage, [], time.perf_counter() - started, status="error")
            raise
        record_stage(self._stage, nodes, time.perf_counter() - started)
        return nodes


def traced(retriever: Any, stage: str) -> Any:
    # Keep the ordinary retriever identity/API when diagnostics are not enabled.
    return TracedRetriever(retriever, stage) if _TRACE.get() is not None else retriever
