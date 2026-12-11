"""Local query instructions require explicit capability; remote calls stay unchanged."""
from __future__ import annotations

import httpx
import pytest

from deeptutor.services.embedding.adapters.base import EmbeddingRequest
from deeptutor.services.embedding.adapters.openai_compatible import OpenAICompatibleEmbeddingAdapter
from deeptutor.services.embedding.config import EmbeddingConfig
from deeptutor.services.embedding.client import EmbeddingClient
from deeptutor.services.embedding.local_retrieval_protocol import (
    PROTOCOL, VERSION, QUERY_INSTRUCTION_ID, capability_url,
)

MODEL = "qwen3-embedding-0.6b"


def capability():
    return {"capabilities": {"local_retrieval": {
        "protocol": PROTOCOL, "version": VERSION, "model": MODEL,
        "query_instruction_id": QUERY_INSTRUCTION_ID,
        "input_types": ["search_query", "search_document"],
    }}}


@pytest.mark.parametrize("endpoint,expected", [
    ("http://127.0.0.1:8123/v1/embeddings", "http://127.0.0.1:8123/health"),
    ("http://127.0.0.1:8124/v1/embeddings", "http://127.0.0.1:8124/health"),
    ("http://[::1]:9124/v1/embeddings", "http://[::1]:9124/health"),
    ("https://api.example.test/v1/embeddings", None),
    ("http://192.168.1.10:8123/v1/embeddings", None),
    ("http://localhost:8123/v1/embeddings", None),
    ("http://127.0.0.1:8123/other/embeddings", None),
    ("http://127.0.0.1:8123/v1/embeddings?key=private", None),
    ("http://private:secret@127.0.0.1:8123/v1/embeddings", None),
    ("http://127.0.0.1:invalid/v1/embeddings", None),
])
def test_discovery_is_literal_loopback_and_model_scoped(endpoint, expected):
    assert capability_url(endpoint, MODEL) == expected
    assert capability_url(endpoint, "other-model") is None


def fake_http(monkeypatch, *, health=None, acknowledgement=True, bad_ack=False):
    calls = []

    async def get(self, url, **kwargs):
        calls.append(("GET", url, kwargs))
        return httpx.Response(200, json=health or {"ok": True}, request=httpx.Request("GET", url))

    async def post(self, url, **kwargs):
        body = kwargs["json"]
        calls.append(("POST", url, dict(body)))
        response = {"model": MODEL, "data": [{"index": i, "embedding": [1.0, 0.0]}
                                             for i, _ in enumerate(body["input"])]}
        if acknowledgement:
            role = body.get("input_type")
            response["local_retrieval"] = {
                "protocol": PROTOCOL, "version": VERSION, "input_type": role,
                "query_instruction_id": ("unexpected" if bad_ack else QUERY_INSTRUCTION_ID)
                    if role == "search_query" else None,
            }
        return httpx.Response(200, json=response, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    return calls


def adapter(url="http://127.0.0.1:8124/v1/embeddings", model=MODEL):
    return OpenAICompatibleEmbeddingAdapter({"model": model, "base_url": url, "api_key": "",
                                             "dimensions": 2, "send_dimensions": False})


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["search_query", "search_document"])
async def test_negotiated_role_preserves_exact_input_and_caches_discovery(monkeypatch, role):
    calls = fake_http(monkeypatch, health=capability())
    instance = adapter()
    texts = ["  数学期望 P(A|B)\n", "重复", "重复"]
    for _ in range(2):
        result = await instance.embed(EmbeddingRequest(model=MODEL, texts=texts, input_type=role))
        assert len(result.embeddings) == 3
    assert len([r for r in calls if r[0] == "GET"]) == 1
    for _, url, body in [r for r in calls if r[0] == "POST"]:
        assert url == instance.base_url
        assert body == {"input": texts, "model": MODEL, "input_type": role}


@pytest.mark.asyncio
async def test_old_local_server_retains_legacy_payload(monkeypatch, caplog):
    calls = fake_http(monkeypatch, acknowledgement=False)
    with caplog.at_level("INFO"):
        await adapter().embed(EmbeddingRequest(model=MODEL, texts=["question"], input_type="search_query"))
    assert calls[-1][2] == {"input": ["question"], "model": MODEL}
    assert "not advertised" in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("url,model", [
    ("https://api.example.test/v1/embeddings", MODEL),
    ("http://192.168.1.8:8123/v1/embeddings", MODEL),
    ("http://127.0.0.1:8123/v1/embeddings", "other-model"),
])
async def test_remote_and_other_models_never_probe_or_change_payload(monkeypatch, url, model):
    calls = fake_http(monkeypatch, health=capability())
    await adapter(url, model).embed(EmbeddingRequest(model=model, texts=["original"], input_type="search_query"))
    assert len(calls) == 1 and calls[0][0] == "POST"
    assert calls[0][2] == {"input": ["original"], "model": model}


@pytest.mark.asyncio
@pytest.mark.parametrize("ack,bad", [(False, False), (True, True)])
async def test_negotiated_role_must_be_acknowledged(monkeypatch, ack, bad):
    fake_http(monkeypatch, health=capability(), acknowledgement=ack, bad_ack=bad)
    with pytest.raises(ValueError, match="acknowledge"):
        await adapter().embed(EmbeddingRequest(model=MODEL, texts=["question"], input_type="search_query"))


@pytest.mark.asyncio
async def test_known_incompatible_protocol_is_not_silently_downgraded(monkeypatch):
    health = capability()
    health["capabilities"]["local_retrieval"]["version"] = 2
    calls = fake_http(monkeypatch, health=health)
    with pytest.raises(ValueError, match="incompatible"):
        await adapter().embed(EmbeddingRequest(model=MODEL, texts=["question"], input_type="search_query"))
    assert all(r[0] == "GET" for r in calls)


@pytest.mark.asyncio
async def test_real_client_retains_local_role_and_drops_remote_role(monkeypatch):
    calls = fake_http(monkeypatch, health=capability())
    for url in ("http://127.0.0.1:8124/v1/embeddings", "https://api.example.test/v1/embeddings"):
        client = EmbeddingClient(EmbeddingConfig(model=MODEL, api_key="", binding="custom", base_url=url, dim=2))
        await client.embed(["question"], input_type="search_query")
    posts = [row for row in calls if row[0] == "POST"]
    assert posts[0][2]["input_type"] == "search_query"
    assert "input_type" not in posts[1][2]
