"""WP-05 Backend Verification: Dynamic Local Embedding Dimension Probing."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest

from deeptutor.services.local_runtime_probe import (
    infer_local_embedding_dimension,
    probe_local_runtimes,
)


def test_infer_local_embedding_dimension_prefers_model_info_then_families_else_none() -> None:
    # Exact Ollama /api/show model_info wins over name heuristics
    assert (
        infer_local_embedding_dimension(
            "custom-embed:latest",
            {"model_info": {"nomic-bert.embedding_length": 768}},
        )
        == 768
    )
    assert infer_local_embedding_dimension("nomic-embed-text:latest") == 768
    assert infer_local_embedding_dimension("gte-multilingual-base:latest") == 768
    assert infer_local_embedding_dimension("bge-small-zh-v1.5:latest") == 512
    assert infer_local_embedding_dimension("all-minilm:l6-v2") == 384
    assert infer_local_embedding_dimension("bge-m3:latest") == 1024
    assert infer_local_embedding_dimension("qwen3-embedding:4b") == 2560
    assert infer_local_embedding_dimension("qwen3-embedding:8b") == 4096
    # Unknown custom model returns None instead of lying with hardcoded 1024!
    assert infer_local_embedding_dimension("my-proprietary-embed:v1") is None


def test_probe_local_runtimes_reports_dynamic_embed_dimension(monkeypatch: pytest.MonkeyPatch) -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/api/tags"):
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": "qwen2.5:7b", "size": 4_000_000_000, "details": {"parameter_size": "7B"}},
                        {"name": "nomic-embed-text:latest", "size": 300_000_000, "details": {}},
                    ]
                },
            )
        if url.endswith("/api/ps"):
            return httpx.Response(200, json={"models": []})
        if url.endswith("/api/show"):
            body = request.read().decode("utf-8")
            if "nomic-embed-text" in body:
                return httpx.Response(
                    200,
                    json={
                        "capabilities": ["embedding"],
                        "model_info": {"nomic-bert.embedding_length": 768, "nomic-bert.context_length": 2048},
                    },
                )
            return httpx.Response(
                200,
                json={
                    "capabilities": ["completion"],
                    "model_info": {"qwen2.context_length": 32768},
                },
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(_handler)
    orig_client = httpx.AsyncClient

    def _patched_client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = transport
        return orig_client(*args, **kwargs)

    monkeypatch.setattr("deeptutor.services.local_runtime_probe.httpx.AsyncClient", _patched_client)
    res = asyncio.run(probe_local_runtimes())
    assert res["detected_any"] is True
    assert res["recommended"]["embed_model"] == "nomic-embed-text:latest"
    assert res["recommended"]["embed_dimension"] == 768
