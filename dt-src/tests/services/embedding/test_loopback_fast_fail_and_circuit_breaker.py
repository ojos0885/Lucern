"""Deterministic tests for loopback fast-fail, 30s circuit breakers, and query LRU caches."""

from __future__ import annotations

import asyncio
import io
import json
import socket
import ssl
import time
import urllib.error

import httpx
import pytest
from deeptutor.services.rag.chunk_types import NodeWithScore, TextNode

from deeptutor.services.embedding.adapters import ollama as ollama_mod
from deeptutor.services.embedding.adapters import openai_compatible as oc_mod
from deeptutor.services.embedding.adapters.base import EmbeddingProviderError, EmbeddingRequest
from deeptutor.services.embedding.adapters.ollama import (
    OllamaEmbeddingAdapter,
    clear_ollama_client_cache,
)
from deeptutor.services.embedding.adapters.openai_compatible import (
    OpenAICompatibleEmbeddingAdapter,
    clear_embedding_client_cache,
)
from deeptutor.services.embedding.client import (
    EmbeddingClient,
    clear_embedding_query_cache,
    reset_embedding_client,
)
from deeptutor.services.embedding.config import EmbeddingConfig
from deeptutor.services.rag.pipelines.native import rerank as rerank_mod


@pytest.fixture(autouse=True)
def _clean_caches():
    clear_embedding_client_cache()
    clear_embedding_query_cache()
    clear_ollama_client_cache()
    rerank_mod.clear_reranker_cache()
    reset_embedding_client()
    yield
    clear_embedding_client_cache()
    clear_embedding_query_cache()
    clear_ollama_client_cache()
    rerank_mod.clear_reranker_cache()
    reset_embedding_client()


def _make_config(
    binding: str = "openai",
    *,
    model: str = "text-embedding-3-small",
    base_url: str = "https://api.example.com/v1/embeddings",
) -> EmbeddingConfig:
    return EmbeddingConfig(
        model=model,
        api_key="sk-test",
        base_url=base_url,
        effective_url=base_url,
        binding=binding,
        provider_name=binding,
        provider_mode="local" if "127.0.0.1" in base_url or "localhost" in base_url else "standard",
        dim=4,
        send_dimensions=False,
        batch_size=8,
        request_timeout=30,
    )


@pytest.mark.asyncio
async def test_embedding_client_sets_is_query_without_leaking_input_type(monkeypatch) -> None:
    from deeptutor.services.embedding import client as client_mod

    seen: list[EmbeddingRequest] = []

    class _OptedOutAdapter:
        SUPPORTS_INPUT_TYPE = False

        def __init__(self, _cfg):
            pass

        async def embed(self, request: EmbeddingRequest):
            seen.append(request)
            return type(
                "Resp",
                (),
                {
                    "embeddings": [[0.1, 0.2, 0.3, 0.4] for _ in request.texts],
                    "usage": {},
                },
            )()

    monkeypatch.setattr(client_mod, "_resolve_adapter_class", lambda _b: _OptedOutAdapter)
    client = EmbeddingClient(_make_config("jina", base_url="https://api.jina.test/v1/embeddings"))

    await client.embed(["what is bayesian inference"], input_type="search_query")
    await client.embed(["doc a", "doc b"], input_type="search_query")
    await client.embed(["doc single"], input_type="search_document")

    assert len(seen) == 3
    assert seen[0].is_query is True
    assert seen[0].input_type is None
    assert seen[1].is_query is False
    assert seen[1].input_type is None
    assert seen[2].is_query is False
    assert seen[2].input_type is None


@pytest.mark.asyncio
async def test_openai_compatible_loopback_fast_fail_breaker_and_half_open_recovery(
    monkeypatch,
) -> None:
    clock = [100.0]
    monkeypatch.setattr(oc_mod.time, "monotonic", lambda: clock[0])

    post_calls = 0
    offline = True

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            self.kwargs = kwargs

        async def post(self, url, **kwargs):
            nonlocal post_calls
            post_calls += 1
            if offline:
                raise httpx.ConnectError("connection refused")
            return httpx.Response(
                200,
                json={"data": [{"embedding": [1.0, 2.0]}], "model": "custom-embed"},
                request=httpx.Request("POST", url),
            )

        async def aclose(self):
            pass

    async def _forbid_sleep(_delay: float) -> None:
        raise AssertionError("Loopback ConnectError must NOT sleep or backoff")

    monkeypatch.setattr(oc_mod.httpx, "AsyncClient", _FakeAsyncClient)
    monkeypatch.setattr(asyncio, "sleep", _forbid_sleep)

    adapter = OpenAICompatibleEmbeddingAdapter(
        {
            "api_key": "sk-no-key-required",
            "base_url": "http://127.0.0.1:18999/v1/embeddings",
            "model": "custom-embed",
            "request_timeout": 60,
        }
    )
    req = EmbeddingRequest(
        texts=["theorem 1"], model="custom-embed", input_type="search_query", is_query=True
    )

    t0 = time.perf_counter()
    with pytest.raises(EmbeddingProviderError, match="unreachable"):
        await adapter.embed(req)
    first_elapsed = time.perf_counter() - t0
    assert post_calls == 1
    assert first_elapsed < 0.30

    # Second call within 30s hits the open circuit breaker with 0 socket/post attempts.
    t1 = time.perf_counter()
    with pytest.raises(EmbeddingProviderError, match="circuit breaker open"):
        await adapter.embed(req)
    second_elapsed = time.perf_counter() - t1
    assert post_calls == 1
    assert second_elapsed < 0.05

    # After 30s, 1 half-open probe is permitted and resets the breaker on response.
    clock[0] += 31.0
    offline = False
    resp = await adapter.embed(req)
    assert resp.embeddings == [[1.0, 2.0]]
    assert post_calls == 2


@pytest.mark.asyncio
async def test_openai_compatible_interactive_timeout_and_trust_env(monkeypatch) -> None:
    captured: list[dict] = []

    class _SpyAsyncClient:
        def __init__(self, *args, **kwargs):
            captured.append(kwargs)

        async def post(self, url, **kwargs):
            return httpx.Response(
                200,
                json={"data": [{"embedding": [0.5, 0.5]}], "model": "text-embedding-3-small"},
                request=httpx.Request("POST", url),
            )

        async def aclose(self):
            pass

    monkeypatch.setattr(oc_mod.httpx, "AsyncClient", _SpyAsyncClient)

    local_adapter = OpenAICompatibleEmbeddingAdapter(
        {
            "api_key": "",
            "base_url": "http://[::1]:8123/v1/embeddings",
            "model": "custom-embed",
            "request_timeout": 60,
        }
    )
    await local_adapter.embed(
        EmbeddingRequest(texts=["q"], model="custom-embed", input_type="search_query", is_query=True)
    )
    assert captured[-1]["trust_env"] is False
    assert captured[-1]["timeout"].connect == 0.12
    assert captured[-1]["timeout"].read == 10.0

    cloud_adapter = OpenAICompatibleEmbeddingAdapter(
        {
            "api_key": "sk-test",
            "base_url": "https://api.example.com/v1/embeddings",
            "model": "text-embedding-3-small",
            "request_timeout": 60,
        }
    )
    await cloud_adapter.embed(
        EmbeddingRequest(
            texts=["q2"], model="text-embedding-3-small", input_type="search_query", is_query=True
        )
    )
    assert captured[-1]["trust_env"] is True
    assert captured[-1]["timeout"].connect == 1.5
    assert captured[-1]["timeout"].read == 15.0


@pytest.mark.asyncio
async def test_openai_compatible_cloud_lru_accepts_up_to_2048_chars(monkeypatch) -> None:
    post_calls = 0

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def post(self, url, **kwargs):
            nonlocal post_calls
            post_calls += 1
            return httpx.Response(
                200,
                json={"data": [{"embedding": [0.1, 0.9]}], "model": "text-embedding-3-small"},
                request=httpx.Request("POST", url),
            )

        async def aclose(self):
            pass

    monkeypatch.setattr(oc_mod.httpx, "AsyncClient", _FakeAsyncClient)
    adapter = OpenAICompatibleEmbeddingAdapter(
        {
            "api_key": "sk-test",
            "base_url": "https://api.example.com/v1/embeddings",
            "model": "text-embedding-3-small",
        }
    )
    long_query = "x" * 1500
    req = EmbeddingRequest(
        texts=[long_query],
        model="text-embedding-3-small",
        input_type="search_query",
        is_query=True,
    )
    r1 = await adapter.embed(req)
    r2 = await adapter.embed(req)
    assert post_calls == 1
    assert r1.embeddings == r2.embeddings == [[0.1, 0.9]]
    assert r2.usage.get("cache_hit") is True


@pytest.mark.asyncio
async def test_ollama_loopback_pooling_fast_fail_breaker_and_recovery(monkeypatch) -> None:
    clock = [200.0]
    monkeypatch.setattr(ollama_mod.time, "monotonic", lambda: clock[0])

    post_calls = 0
    offline = True
    captured_timeouts: list[httpx.Timeout] = []
    captured_trust_env: list[bool] = []

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            captured_timeouts.append(kwargs["timeout"])
            captured_trust_env.append(kwargs["trust_env"])

        async def post(self, url, **kwargs):
            nonlocal post_calls
            post_calls += 1
            if offline:
                raise httpx.ConnectError("connection refused")
            return httpx.Response(
                200,
                json={"embeddings": [[0.3, 0.7]], "model": "nomic-embed-text"},
                request=httpx.Request("POST", url),
            )

        async def aclose(self):
            pass

    monkeypatch.setattr(ollama_mod.httpx, "AsyncClient", _FakeAsyncClient)
    adapter = OllamaEmbeddingAdapter(
        {
            "api_key": "",
            "base_url": "http://localhost:11434/api/embed",
            "model": "nomic-embed-text",
            "request_timeout": 60,
        }
    )
    req = EmbeddingRequest(texts=["entropy"], model="nomic-embed-text", is_query=True)

    with pytest.raises(ConnectionError, match="Cannot connect to Ollama"):
        await adapter.embed(req)
    assert post_calls == 1
    assert captured_trust_env == [False]
    assert captured_timeouts[0].connect == 0.12
    assert captured_timeouts[0].read == 10.0

    # Breaker open: 0 network attempts.
    t0 = time.perf_counter()
    with pytest.raises(ConnectionError, match="circuit breaker open"):
        await adapter.embed(req)
    assert post_calls == 1
    assert (time.perf_counter() - t0) < 0.05

    # Half-open recovery after 30s.
    clock[0] += 31.0
    offline = False
    resp = await adapter.embed(req)
    assert resp.embeddings == [[0.3, 0.7]]
    assert post_calls == 2


@pytest.mark.asyncio
async def test_embedding_client_query_lru_caches_across_providers_and_isolates_protocol(
    monkeypatch,
) -> None:
    from deeptutor.services.embedding import client as client_mod

    calls: list[tuple[str, list[str]]] = []

    class _SpyAdapter:
        SUPPORTS_INPUT_TYPE = True

        def __init__(self, cfg):
            self.cfg = cfg

        async def embed(self, request: EmbeddingRequest):
            calls.append((str(self.cfg.get("base_url")), list(request.texts)))
            return type(
                "Resp",
                (),
                {
                    "embeddings": [[1.0, 2.0, 3.0, 4.0] for _ in request.texts],
                    "usage": {},
                },
            )()

    monkeypatch.setattr(client_mod, "_resolve_adapter_class", lambda _b: _SpyAdapter)

    # 1. Ollama + localhost + cloud hit EmbeddingClient._QUERY_LRU in 0 adapter calls on repeat.
    for binding, url, model in [
        ("ollama", "http://localhost:11434/api/embed", "nomic-embed-text"),
        ("openai", "http://localhost:8123/v1/embeddings", "custom-model"),
        ("openai", "https://api.example.com/v1/embeddings", "text-embedding-3-small"),
    ]:
        client = EmbeddingClient(_make_config(binding, model=model, base_url=url))
        v1 = await client.embed(["bayes theorem"], input_type="search_query")
        v2 = await client.embed(["bayes theorem"], input_type="search_query")
        assert v1 == v2 == [[1.0, 2.0, 3.0, 4.0]]
    assert len(calls) == 3

    # 2. Clearing query cache forces re-fetch; search_document is never cached.
    clear_embedding_query_cache()
    doc_client = EmbeddingClient(_make_config("ollama", model="nomic-embed-text", base_url="http://localhost:11434/api/embed"))
    await doc_client.embed(["bayes theorem"], input_type="search_document")
    await doc_client.embed(["bayes theorem"], input_type="search_document")
    assert len(calls) == 5

    # 3. capability_url is not None (127.0.0.1 + qwen3-embedding-0.6b) is isolated from _QUERY_LRU.
    proto_client = EmbeddingClient(
        _make_config(
            "custom",
            model="qwen3-embedding-0.6b",
            base_url="http://127.0.0.1:8124/v1/embeddings",
        )
    )
    await proto_client.embed(["isolated"], input_type="search_query")
    await proto_client.embed(["isolated"], input_type="search_query")
    assert len(calls) == 7


def test_rerank_loopback_fast_fail_and_30s_circuit_breaker(monkeypatch) -> None:
    clock = [300.0]
    monkeypatch.setattr(rerank_mod.time, "monotonic", lambda: clock[0])
    monkeypatch.setenv("DEEPTUTOR_RERANK_REMOTE", "1")
    monkeypatch.setenv("DEEPTUTOR_RERANK_URL", "http://127.0.0.1:18123/v1/rerank")

    calls: list[tuple[str, str]] = []
    offline = True

    def _fake_local_open(req, timeout):
        calls.append((req.method, req.full_url))
        if offline:
            raise urllib.error.URLError("connection refused")
        if req.method == "GET":
            return io.BytesIO(json.dumps({"rerank_model": "bge-reranker-base"}).encode())
        return io.BytesIO(
            json.dumps({"results": [{"index": 0, "logit": 2.0}]}).encode()
        )

    fallback_sentinel = [NodeWithScore(node=TextNode(text="fallback"), score=0.5)]
    monkeypatch.setattr(rerank_mod, "_local_open", _fake_local_open)
    monkeypatch.setattr(rerank_mod, "_configured_open", _fake_local_open)
    monkeypatch.setattr(rerank_mod, "_ORIGINAL_RERANK_NODES", lambda *a, **kw: fallback_sentinel)

    nodes = [NodeWithScore(node=TextNode(text="passage"))]

    # First call: GET /health fails -> skips redundant POST /v1/rerank, trips 30s breaker, falls back.
    t0 = time.perf_counter()
    res1 = rerank_mod.rerank_nodes("query", nodes, top_k=1, model_name="bge-reranker-base")
    assert res1 is fallback_sentinel
    assert calls == [("GET", "http://127.0.0.1:18123/health")]
    assert (time.perf_counter() - t0) < 0.15

    # Second call within 30s: 0 network calls!
    t1 = time.perf_counter()
    res2 = rerank_mod.rerank_nodes("query", nodes, top_k=1, model_name="bge-reranker-base")
    assert res2 is fallback_sentinel
    assert len(calls) == 1
    assert (time.perf_counter() - t1) < 0.05

    # After 30s, half-open probe succeeds and resets breaker.
    clock[0] += 31.0
    offline = False
    res3 = rerank_mod.rerank_nodes("query", nodes, top_k=1, model_name="bge-reranker-base")
    assert len(res3) == 1
    assert res3[0].node.text == "passage"
    assert ("POST", "http://127.0.0.1:18123/v1/rerank") in calls


def test_rerank_real_unbound_loopback_socket_fast_fails_and_trips_breaker(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.services.network_gateway import application_http_options as _  # noqa: F401
    from deeptutor.services.path_service import PathService
    from deeptutor.utils.pinned_http import PinnedTransport as _PinnedTransport  # noqa: F401

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "dt_home"))
    PathService.reset_instance()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            port = int(sock.getsockname()[1])

        monkeypatch.setenv("DEEPTUTOR_RERANK_REMOTE", "1")
        monkeypatch.setenv("DEEPTUTOR_RERANK_URL", f"http://127.0.0.1:{port}/v1/rerank")
        fallback_sentinel = [NodeWithScore(node=TextNode(text="fallback"), score=0.5)]
        monkeypatch.setattr(rerank_mod, "_ORIGINAL_RERANK_NODES", lambda *a, **kw: fallback_sentinel)

        nodes = [NodeWithScore(node=TextNode(text="passage"))]

        t0 = time.perf_counter()
        res1 = rerank_mod.rerank_nodes("query", nodes, top_k=1, model_name="bge-reranker-base")
        elapsed1 = time.perf_counter() - t0
        assert res1 is fallback_sentinel
        assert elapsed1 < 0.30

        t1 = time.perf_counter()
        res2 = rerank_mod.rerank_nodes("query", nodes, top_k=1, model_name="bge-reranker-base")
        elapsed2 = time.perf_counter() - t1
        assert res2 is fallback_sentinel
        assert elapsed2 < 0.05
    finally:
        PathService.reset_instance()


@pytest.mark.asyncio
async def test_embedding_client_skips_media_attempt_on_open_breaker_and_logs_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import logging
    from deeptutor.services import media_budget as mb_mod

    media_calls = 0
    orig_media_attempt = mb_mod.media_attempt

    def _spy_media_attempt(*args, **kwargs):
        nonlocal media_calls
        media_calls += 1
        return orig_media_attempt(*args, **kwargs)

    class _DeadAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def post(self, *args, **kwargs):
            raise httpx.ConnectError("connection refused")

        async def aclose(self):
            pass

    monkeypatch.setattr(mb_mod, "media_attempt", _spy_media_attempt)
    monkeypatch.setattr(oc_mod.httpx, "AsyncClient", _DeadAsyncClient)

    cfg = _make_config(
        "custom",
        model="custom-local",
        base_url="http://127.0.0.1:18998/v1/embeddings",
    )
    client = EmbeddingClient(cfg)

    with caplog.at_level(logging.WARNING, logger="deeptutor.services.embedding.client"):
        caplog.clear()
        with pytest.raises(EmbeddingProviderError, match="unreachable"):
            await client.embed(["q1"], input_type="search_query")
        assert media_calls == 1
        assert client.adapter.is_loopback_breaker_open() is True

        with pytest.raises(EmbeddingProviderError, match="circuit breaker open"):
            await client.embed(["q2"], input_type="search_query")
        # Open breaker must bypass media_attempt() completely.
        assert media_calls == 1

    client_records = [
        r for r in caplog.records if r.name == "deeptutor.services.embedding.client"
    ]
    assert len(client_records) == 2
    assert all(r.levelno == logging.WARNING and r.exc_info is None for r in client_records)


@pytest.mark.asyncio
async def test_qwen3_unbound_loopback_performs_single_health_connect_and_trips_breaker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = int(sock.getsockname()[1])

    get_calls = 0
    post_calls = 0
    orig_get = httpx.AsyncClient.get
    orig_post = httpx.AsyncClient.post

    async def _spy_get(self: httpx.AsyncClient, url: str, **kwargs):
        nonlocal get_calls
        get_calls += 1
        return await orig_get(self, url, **kwargs)

    async def _spy_post(self: httpx.AsyncClient, url: str, **kwargs):
        nonlocal post_calls
        post_calls += 1
        return await orig_post(self, url, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "get", _spy_get)
    monkeypatch.setattr(httpx.AsyncClient, "post", _spy_post)

    adapter = OpenAICompatibleEmbeddingAdapter(
        {
            "api_key": "",
            "base_url": f"http://127.0.0.1:{port}/v1/embeddings",
            "model": "qwen3-embedding-0.6b",
            "request_timeout": 30,
        }
    )
    req = EmbeddingRequest(
        texts=["theorem 1"],
        model="qwen3-embedding-0.6b",
        input_type="search_query",
        is_query=True,
    )

    t0 = time.perf_counter()
    with pytest.raises(EmbeddingProviderError, match="unreachable"):
        await adapter.embed(req)
    elapsed1 = time.perf_counter() - t0
    assert get_calls == 1
    assert post_calls == 0
    assert elapsed1 < 0.15
    assert adapter.is_loopback_breaker_open() is True

    t1 = time.perf_counter()
    with pytest.raises(EmbeddingProviderError, match="circuit breaker open"):
        await adapter.embed(req)
    elapsed2 = time.perf_counter() - t1
    assert get_calls == 1
    assert post_calls == 0
    assert elapsed2 < 0.05


@pytest.mark.asyncio
async def test_ollama_ssl_verify_skips_http_and_verifies_https(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DISABLE_SSL_VERIFY", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)

    captured_verifies: list[object] = []

    class _SpyAsyncClient:
        def __init__(self, *args, **kwargs):
            captured_verifies.append(kwargs.get("verify"))

        async def post(self, url, **kwargs):
            return httpx.Response(
                200,
                json={"embeddings": [[0.2, 0.8]], "model": "nomic-embed-text"},
                request=httpx.Request("POST", url),
            )

        async def aclose(self):
            pass

    monkeypatch.setattr(ollama_mod.httpx, "AsyncClient", _SpyAsyncClient)

    http_adapter = OllamaEmbeddingAdapter(
        {
            "api_key": "",
            "base_url": "http://localhost:11434/api/embed",
            "model": "nomic-embed-text",
            "request_timeout": 10,
        }
    )
    await http_adapter.embed(
        EmbeddingRequest(texts=["hello"], model="nomic-embed-text", is_query=True)
    )
    assert captured_verifies[-1] is False

    https_adapter = OllamaEmbeddingAdapter(
        {
            "api_key": "",
            "base_url": "https://ollama.example/api/embed",
            "model": "nomic-embed-text",
            "request_timeout": 10,
        }
    )
    await https_adapter.embed(
        EmbeddingRequest(texts=["hello"], model="nomic-embed-text", is_query=True)
    )
    https_verify = captured_verifies[-1]
    assert isinstance(https_verify, ssl.SSLContext)
    assert https_verify.verify_mode == ssl.CERT_REQUIRED
    assert https_verify.check_hostname is True
