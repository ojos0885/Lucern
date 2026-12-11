"""Evaluation-only raw-history dense retrieval and optional cross-encoder ranking.

Models are injected; importing this module never imports a model SDK or creates
an index. No active user memory, settings, credentials, or gold labels are read.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
import math
import time
from typing import Any

from deeptutor.services.memory.evaluation import AdapterResult, CaseInput, Evidence

Embedder = Callable[[Sequence[str]], Sequence[Sequence[float]]]
Reranker = Callable[[str, Sequence[str]], Sequence[float]]


@dataclass(frozen=True)
class RetrievalConfig:
    """Character windows and retrieval depths, independent of evidence packing."""

    window_chars: int = 600
    overlap_chars: int = 150
    candidates: int = 128
    top_k: int = 15

    def __post_init__(self) -> None:
        values = (self.window_chars, self.overlap_chars, self.candidates, self.top_k)
        if any(isinstance(value, bool) or not isinstance(value, int) for value in values):
            raise ValueError("Retrieval sizes must be integers")
        if self.window_chars < 1 or not 0 <= self.overlap_chars < self.window_chars:
            raise ValueError("Require 0 <= overlap_chars < window_chars")
        if not 1 <= self.top_k <= self.candidates:
            raise ValueError("Require 1 <= top_k <= candidates")


def _vectors(values: Sequence[Sequence[float]], count: int) -> list[list[float]]:
    vectors = [[float(value) for value in vector] for vector in values]
    if len(vectors) != count or not vectors or not vectors[0]:
        raise ValueError("Embedding count/dimensions do not match the inputs")
    width = len(vectors[0])
    normalized = []
    for vector in vectors:
        if len(vector) != width or not all(math.isfinite(value) for value in vector):
            raise ValueError("Embeddings must have equal dimensions and finite values")
        norm = math.hypot(*vector)
        if norm == 0 or not math.isfinite(norm):
            raise ValueError("Embeddings must have finite nonzero norms")
        normalized.append([value / norm for value in vector])
    return normalized


class RawHistoryRAG:
    """Build an isolated per-case dense index, then optionally rerank candidates."""

    def __init__(
        self,
        embed: Embedder,
        rerank: Reranker | None = None,
        *,
        config: RetrievalConfig = RetrievalConfig(),
        model_info: Mapping[str, Any] | None = None,
    ) -> None:
        self.embed = embed
        self.rerank = rerank
        self.config = config
        self.model_info = dict(model_info or {})

    async def __call__(self, context: CaseInput) -> AdapterResult:
        return await asyncio.to_thread(self._retrieve, context)

    def _retrieve(self, context: CaseInput) -> AdapterResult:
        config = self.config
        windows: list[Evidence] = []
        sources: dict[str, str] = {}
        for index, item in enumerate(context.history):
            start = 0
            while start < len(item.text):
                end = min(start + config.window_chars, len(item.text))
                identifier = f"raw:{index}:{start}:{end}"
                windows.append(Evidence(identifier, f"{item.timestamp} {item.text[start:end]}"))
                sources[identifier] = item.identifier
                if end == len(item.text):
                    break
                start = end - config.overlap_chars
        metadata: dict[str, Any] = {
            "window_chars": config.window_chars,
            "overlap_chars": config.overlap_chars,
            "candidate_limit": config.candidates,
            "top_k": config.top_k,
            "window_count": len(windows),
            "reranker_executed": False,
            "model_info": dict(self.model_info),
            "corpus_embedding_seconds": 0.0,
            "query_embedding_seconds": 0.0,
            "rerank_seconds": 0.0,
            "index_scope": "rebuilt from visible history for each case and adapter",
        }
        if not windows:
            return AdapterResult((), True, sources, metadata)
        started = time.perf_counter()
        corpus = self.embed([window.text for window in windows])
        metadata["corpus_embedding_seconds"] = time.perf_counter() - started
        started = time.perf_counter()
        query = self.embed([context.query])
        metadata["query_embedding_seconds"] = time.perf_counter() - started
        vectors = _vectors(corpus, len(windows))
        query_vector = _vectors(query, 1)[0]
        if len(query_vector) != len(vectors[0]):
            raise ValueError("Query and corpus embedding dimensions differ")
        scores = [
            sum(a * b for a, b in zip(vector, query_vector, strict=True)) for vector in vectors
        ]
        # Later chronological windows win exact dense-score ties.
        indices = sorted(
            range(len(windows)), key=lambda index: (scores[index], index), reverse=True
        )
        candidates = indices[: config.candidates]
        metadata["dense_candidates"] = [
            {"id": windows[index].identifier, "score": scores[index]} for index in candidates
        ]
        if self.rerank is not None:
            started = time.perf_counter()
            rerank_scores = [
                float(value)
                for value in self.rerank(
                    context.query, [windows[index].text for index in candidates]
                )
            ]
            metadata["rerank_seconds"] = time.perf_counter() - started
            if len(rerank_scores) != len(candidates) or not all(
                math.isfinite(value) for value in rerank_scores
            ):
                raise ValueError("Reranker must return one finite score per candidate")
            metadata["reranker_executed"] = True
            metadata["rerank_scores"] = rerank_scores
            # Stable ties retain dense retrieval order.
            order = sorted(
                range(len(candidates)), key=lambda index: rerank_scores[index], reverse=True
            )
            candidates = [candidates[index] for index in order]
        return AdapterResult(
            tuple(windows[index] for index in candidates[: config.top_k]), True, sources, metadata
        )


def _normalize_http_endpoint(raw_url: str, *, suffix: str) -> str:
    from urllib.parse import urlparse

    url = (raw_url or "").strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Expected http(s) URL, got {raw_url!r}")
    if url.endswith(suffix):
        return url
    if url.endswith("/v1"):
        return f"{url}/{suffix.removeprefix('/v1/')}"
    return f"{url}{suffix}"


def http_retrieval_adapters(
    config: RetrievalConfig,
    *,
    embedding_url: str,
    embedding_model: str,
    reranker_url: str | None = None,
    reranker_model: str | None = None,
    api_key: str = "",
    reranker_api_key: str = "",
    timeout_seconds: float = 30.0,
) -> tuple[dict[str, RawHistoryRAG], dict[str, Any]]:
    """Build OpenAI-compatible HTTP embedding and optional /v1/rerank adapters."""
    import httpx

    embed_model = (embedding_model or "").strip()
    if not embed_model:
        raise ValueError("embedding_model must be non-empty")
    embed_endpoint = _normalize_http_endpoint(embedding_url, suffix="/v1/embeddings")

    rerank_endpoint: str | None = None
    rerank_model = (reranker_model or "").strip()
    if reranker_url is not None and reranker_url.strip():
        if not rerank_model:
            raise ValueError("reranker_model must be non-empty when reranker_url is configured")
        rerank_endpoint = _normalize_http_endpoint(reranker_url, suffix="/v1/rerank")

    def _headers(token: str) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if token.strip():
            headers["Authorization"] = f"Bearer {token.strip()}"
        return headers

    def _parse_index(
        row: dict[str, Any], pos: int, total: int, seen: Mapping[int, Any], kind: str
    ) -> int:
        idx = row.get("index", pos)
        if isinstance(idx, bool) or not isinstance(idx, int):
            raise ValueError(f"{kind} endpoint returned non-integer index: {idx!r}")
        if not 0 <= idx < total or idx in seen:
            raise ValueError(f"{kind} endpoint returned invalid or duplicate index: {idx}")
        return idx

    def embed(texts: Sequence[str]) -> Sequence[Sequence[float]]:
        if not texts:
            return []
        response = httpx.post(
            embed_endpoint,
            json={"model": embed_model, "input": list(texts)},
            headers=_headers(api_key),
            timeout=timeout_seconds,
            trust_env=False,
            follow_redirects=False,
        )
        response.raise_for_status()
        payload = response.json()
        rows = payload.get("data")
        if not isinstance(rows, list) or len(rows) != len(texts):
            raise ValueError("Embedding endpoint returned mismatched item count")
        embeddings_by_index: dict[int, Sequence[float]] = {}
        for pos, row in enumerate(rows):
            if not isinstance(row, dict) or "embedding" not in row:
                raise ValueError("Embedding endpoint returned malformed item without 'embedding'")
            idx = _parse_index(row, pos, len(texts), embeddings_by_index, "Embedding")
            embeddings_by_index[idx] = row["embedding"]
        if len(embeddings_by_index) != len(texts):
            raise ValueError("Embedding endpoint returned incomplete indices")
        return [embeddings_by_index[idx] for idx in range(len(texts))]

    rerank_fn: Reranker | None = None
    if rerank_endpoint is not None:

        def rerank(query: str, texts: Sequence[str]) -> Sequence[float]:
            if not texts:
                return []
            response = httpx.post(
                rerank_endpoint,
                json={
                    "model": rerank_model,
                    "query": query,
                    "documents": list(texts),
                    "return_documents": False,
                },
                headers=_headers(reranker_api_key or api_key),
                timeout=timeout_seconds,
                trust_env=False,
                follow_redirects=False,
            )
            response.raise_for_status()
            payload = response.json()
            rows = payload.get("results") or payload.get("data")
            if not isinstance(rows, list) or len(rows) != len(texts):
                raise ValueError("Rerank endpoint returned mismatched score count")
            scores_by_index: dict[int, float] = {}
            for pos, row in enumerate(rows):
                if not isinstance(row, dict):
                    raise ValueError("Rerank endpoint returned non-object row")
                idx = _parse_index(row, pos, len(texts), scores_by_index, "Rerank")
                score = row.get("relevance_score", row.get("score"))
                if score is None:
                    raise ValueError("Rerank endpoint row missing relevance_score")
                scores_by_index[idx] = float(score)
            if len(scores_by_index) != len(texts):
                raise ValueError("Rerank endpoint returned incomplete indices")
            return [scores_by_index[idx] for idx in range(len(texts))]

        rerank_fn = rerank

    model_info: dict[str, Any] = {
        "transport": "http",
        "embedding_model": embed_model,
        "embedding_url": embed_endpoint,
        "reranker_model": rerank_model,
        "reranker_url": rerank_endpoint or "",
    }
    adapters: dict[str, RawHistoryRAG] = {
        "raw_dense": RawHistoryRAG(embed, config=config, model_info=model_info),
    }
    if rerank_fn is not None:
        adapters["raw_dense_reranked"] = RawHistoryRAG(
            embed, rerank_fn, config=config, model_info=model_info
        )
    return adapters, model_info
