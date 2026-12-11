"""R83 Batch A tests: Cloud Rerank SSRF/NoRedirect hardening, probe, and test-rerank endpoint."""

from __future__ import annotations

import io
import json
from types import SimpleNamespace
import urllib.error

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers.knowledge import router as knowledge_router
from deeptutor.services.rag.pipelines.native import rerank as rerank_mod


def test_validate_rerank_endpoint_url_allows_cloud_and_loopback_blocks_metadata(monkeypatch):
    import socket

    original = socket.getaddrinfo

    def resolve(host, port, **kwargs):
        if host == "api.siliconflow.cn":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", port))]
        return original(host, port, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    assert (
        rerank_mod._validate_rerank_endpoint_url("https://api.siliconflow.cn/v1/rerank")
        == "https://api.siliconflow.cn/v1/rerank"
    )
    assert (
        rerank_mod._validate_rerank_endpoint_url("http://127.0.0.1:8123/v1/rerank")
        == "http://127.0.0.1:8123/v1/rerank"
    )
    for bad in (
        "file:///etc/passwd",
        "http://169.254.169.254/latest/meta-data/",
        "http://0.0.0.0:8080/v1/rerank",
        "http://[fe80::1]/v1/rerank",
        "ftp://example.com/rerank",
    ):
        with pytest.raises(ValueError):
            rerank_mod._validate_rerank_endpoint_url(bad)


def test_probe_cloud_rerank_ok_and_error_sanitization(monkeypatch):
    class _FakeResp:
        def __init__(self, payload: dict):
            self._payload = json.dumps(payload).encode("utf-8")

        def read(self):
            return self._payload

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(
        rerank_mod,
        "_cloud_open",
        lambda req, timeout: _FakeResp(
            {
                "results": [
                    {"index": 0, "relevance_score": 0.94},
                    {"index": 1, "relevance_score": 0.08},
                ]
            }
        ),
    )

    ok = rerank_mod.probe_cloud_rerank(
        "https://api.siliconflow.cn/v1/rerank",
        "BAAI/bge-reranker-v2-m3",
        api_key="sk-secret",
        timeout=3.0,
    )
    assert ok["ok"] is True
    assert ok["wire_format"] == "standard"
    assert ok["latency_ms"] >= 1
    assert ok["status_code"] == 200

    # Redirect must be reported as redirect_blocked and never echo upstream body
    def _raise_redirect(req, timeout):
        raise urllib.error.HTTPError(
            req.full_url,
            302,
            "Found",
            hdrs={},
            fp=io.BytesIO(b"secret-internal-metadata-body"),
        )

    monkeypatch.setattr(rerank_mod, "_cloud_open", _raise_redirect)
    redir = rerank_mod.probe_cloud_rerank(
        "https://api.siliconflow.cn/v1/rerank",
        "BAAI/bge-reranker-v2-m3",
        api_key="sk-secret",
    )
    assert redir["ok"] is False
    assert redir["error_code"] == "redirect_blocked"
    assert "secret-internal-metadata-body" not in redir["message"]

    # Link-local metadata URL fails before any network call
    blocked = rerank_mod.probe_cloud_rerank(
        "http://169.254.169.254/latest/meta-data",
        "BAAI/bge-reranker-v2-m3",
    )
    assert blocked["ok"] is False
    assert blocked["error_code"] == "invalid_url"


def test_test_rerank_route_admin_guard_and_origin_bound_key_reuse(monkeypatch):
    app = FastAPI()
    app.include_router(knowledge_router)
    client = TestClient(app)

    saved_cfg = {
        "reranker_api_url": "https://api.siliconflow.cn/v1/rerank",
        "reranker_model": "BAAI/bge-reranker-v2-m3",
        "reranker_api_key": "sk-saved-secret",
    }
    monkeypatch.setattr(
        "deeptutor.services.config.get_runtime_settings_service",
        lambda: SimpleNamespace(load_llamaindex=lambda **kwargs: dict(saved_cfg)),
    )

    seen_calls: list[dict] = []

    def _fake_probe(url: str, model: str, *, api_key: str = "", timeout: float = 5.0):
        seen_calls.append({"url": url, "model": model, "api_key": api_key, "timeout": timeout})
        if api_key == "sk-saved-secret":
            return {
                "ok": True,
                "latency_ms": 42,
                "wire_format": "standard",
                "status_code": 200,
                "error_code": "",
                "message": "",
            }
        return {
            "ok": False,
            "latency_ms": 15,
            "wire_format": "standard",
            "status_code": 401,
            "error_code": "auth_error",
            "message": "Authentication failed (HTTP 401).",
        }

    monkeypatch.setattr(rerank_mod, "probe_cloud_rerank", _fake_probe)

    # 1. Non-admin is rejected with 403
    monkeypatch.setattr(
        "deeptutor.multi_user.context.get_current_user",
        lambda: SimpleNamespace(is_admin=False),
    )
    resp_forbidden = client.post(
        "/knowledge-bases/rag-pipelines/llamaindex/test-rerank",
        json={
            "reranker_api_url": "https://api.siliconflow.cn/v1/rerank",
            "reranker_model": "BAAI/bge-reranker-v2-m3",
        },
    )
    assert resp_forbidden.status_code == 403
    assert seen_calls == []

    # 2. Admin + SAME origin reuses stored key
    monkeypatch.setattr(
        "deeptutor.multi_user.context.get_current_user",
        lambda: SimpleNamespace(is_admin=True),
    )
    resp_same = client.post(
        "/knowledge-bases/rag-pipelines/llamaindex/test-rerank",
        json={
            "reranker_api_url": "https://api.siliconflow.cn/v1/rerank",
            "reranker_model": "BAAI/bge-reranker-v2-m3",
        },
    )
    assert resp_same.status_code == 200
    body_same = resp_same.json()
    assert body_same["ok"] is True
    assert body_same["key_reused"] is True
    assert seen_calls[-1]["api_key"] == "sk-saved-secret"

    # 3. Admin + CHANGED host must NOT forward stored key (prevents key exfiltration)
    resp_diff = client.post(
        "/knowledge-bases/rag-pipelines/llamaindex/test-rerank",
        json={
            "reranker_api_url": "https://attacker.example/v1/rerank",
            "reranker_model": "BAAI/bge-reranker-v2-m3",
        },
    )
    assert resp_diff.status_code == 200
    body_diff = resp_diff.json()
    assert body_diff["ok"] is False
    assert body_diff["key_reused"] is False
    assert seen_calls[-1]["api_key"] == ""
    assert "host changed" in body_diff["message"].lower()
