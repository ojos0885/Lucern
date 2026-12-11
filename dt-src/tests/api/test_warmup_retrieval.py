from types import SimpleNamespace

import httpx
import pytest

from deeptutor.api import warmup
from deeptutor.api.warmup import search_problem
from deeptutor.services.rag import embedding_binding


def test_generic_startup_probe_can_be_unrelated_to_a_healthy_book():
    stages = [
        {"stage": "fusion", "count": 2, "status": "ok"},
        {"stage": "rerank", "count": 0, "status": "no_match"},
    ]
    empty = {"answer": "", "content": "", "sources": []}
    assert search_problem(empty, stages) == ""
    assert search_problem(empty)
    assert search_problem(empty, stages[1:])
    assert search_problem(empty, [stages[0], {**stages[1], "status": "error"}])
    assert search_problem({**empty, "needs_reindex": True}, stages)
    assert search_problem({**empty, "error_type": "embedding_binding_unavailable"}, stages)


@pytest.mark.parametrize(("health", "model_ids", "expected"), [
    ("supported", ("short", "short"), ["GET", "POST"]),
    ("supported", ("qualified", "short"), ["GET", "POST"]),
    ("supported", ("short", "qualified"), ["GET", "POST"]),
    ("supported", ("qualified", "qualified"), ["GET"]),
    ("qualified-model", ("short", "qualified"), ["GET", "POST"]),
    ("ready", ("short", "short"), ["GET"]),
    ("older", ("short", "short"), ["GET"]),
    ("wrong-model", ("short", "qualified"), ["GET"]),
    ("broken", ("qualified", "short"), ["GET"]),
    ("redirect", ("short", "short"), ["GET"]),
    ("prepare-timeout", ("short", "short"), ["GET", "POST"]),
])
def test_prepare_contact_is_local_opt_in_and_shared(monkeypatch, health, model_ids, expected):
    name = "qwen3-embedding-0.6b"
    qualified = f"Qwen/{name}"
    profile = {
        "id": "p",
        "binding": "custom",
        "api_key": "test-only",
        "base_url": "http://127.0.0.1:8123/v1/embeddings",
        "models": [{"id": "short", "model": name}, {"id": "qualified", "model": qualified}],
    }
    catalog = {
        "services": {
            "embedding": {"active_profile_id": "p", "active_model_id": "qualified", "profiles": [profile]}
        }
    }
    monkeypatch.setattr(embedding_binding, "load_catalog", lambda: catalog)
    requests = []

    def handle(request):
        requests.append(request)
        if request.method == "POST":
            if health == "prepare-timeout":
                raise httpx.ReadTimeout("response lost")
            return httpx.Response(202, json={"status": "loading"})
        if health == "redirect":
            return httpx.Response(302, headers={"location": "https://example.invalid"})
        if health == "broken":
            raise httpx.ConnectError("unavailable")
        advertised = {
            "protocol": "deeptutor-local-retrieval", "version": 1, "model": name,
            "query_instruction_id": "qwen3-textbook-query-v1",
            "input_types": ["search_document", "search_query"], "prepare_embedding": True,
        }
        if health == "older":
            del advertised["prepare_embedding"]
        if health == "wrong-model":
            advertised["model"] = "another-model"
        if health == "qualified-model":
            advertised["model"] = qualified
        return httpx.Response(200, json={"loaded": health == "ready", "capabilities": {"local_retrieval": advertised}})

    real_client = httpx.Client

    def client(**kwargs):
        assert kwargs["trust_env"] is False and kwargs["follow_redirects"] is False
        return real_client(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(httpx, "Client", client)
    targets = [
        (f"book-{i}", {"embedding_selection": {"profile_id": "p", "model_id": model_id}})
        for i, model_id in enumerate(model_ids)
    ]
    warmup._prepare_bound_embeddings(targets)
    assert [request.method for request in requests] == expected
    for request in requests:
        assert request.url.path == ("/health" if request.method == "GET" else "/v1/local-retrieval/prepare")
        assert "authorization" not in request.headers and not request.content


def test_prepare_skips_unbound_remote_and_changed_models(monkeypatch):
    def no_client(**kwargs):
        pytest.fail("unused provider should not be contacted")

    monkeypatch.setattr(httpx, "Client", no_client)
    monkeypatch.setattr(embedding_binding, "load_catalog", lambda: {})
    config = SimpleNamespace(model="qwen3-embedding-0.6b", base_url=None, effective_url="https://example.invalid/v1/embeddings")
    monkeypatch.setattr(embedding_binding, "binding_status", lambda entry, catalog: (entry["state"], config))
    warmup._prepare_bound_embeddings([
        ("legacy", {}), ("needs rebuild", {"needs_reindex": True, "embedding_selection": {"profile_id": "p"}}),
        ("remote", {"embedding_selection": {"profile_id": "p"}, "state": "ready"}),
        ("changed", {"embedding_selection": {"profile_id": "p"}, "state": "changed"}),
    ])


def test_preparation_catalog_failure_leaves_normal_search_in_charge(monkeypatch):
    def failing_catalog():
        raise RuntimeError("catalog is unavailable")

    monkeypatch.setattr(embedding_binding, "load_catalog", failing_catalog)
    warmup._prepare_bound_embeddings([("book", {"embedding_selection": {"profile_id": "p"}})])
