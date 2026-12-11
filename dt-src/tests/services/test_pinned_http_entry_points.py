"""Ordinary, offline requests through the crawler, gateway settings, and reranker."""

import httpx
import pytest

from deeptutor.services import network_gateway
from deeptutor.services.rag.pipelines.native import rerank
from deeptutor.services.web_source.crawler import crawl_docs_site
from deeptutor.utils import pinned_http


@pytest.fixture
def wire(monkeypatch):
    destinations = []
    calls = []

    def resolve(host, port, type):
        destinations.append((host, port))
        return [(2, type, 0, "", ("8.8.8.8", port))]

    def dispatch(transport, request):
        name = request.headers["host"]
        calls.append((name, request.url.path))
        assert request.url.host == "8.8.8.8"
        assert request.extensions["sni_hostname"] == name
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if request.url.path == "/lesson":
            return httpx.Response(
                200,
                text="<html><body><main><h1>Physics</h1><p>Energy is conserved.</p></main></body></html>",
            )
        if request.url.path == "/v1/rerank":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"index": 0, "relevance_score": 0.9},
                        {"index": 1, "relevance_score": 0.1},
                    ]
                },
            )
        pytest.fail("Unexpected fixture request")

    async def async_dispatch(transport, request):
        return dispatch(transport, request)

    monkeypatch.setattr(pinned_http.socket, "getaddrinfo", resolve)
    monkeypatch.setattr(pinned_http, "environment_proxy", lambda _: None)
    monkeypatch.setattr(network_gateway, "application_http_options", lambda _: {"trust_env": False})
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", async_dispatch)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", dispatch)
    return destinations, calls


@pytest.mark.asyncio
async def test_crawler_pins_robots_and_page(wire):
    result = await crawl_docs_site("https://library.example/lesson", max_pages=1)
    assert result.ok and "Energy" in result.pages[0].markdown
    assert wire == (
        [("library.example", 443)] * 2,
        [("library.example", "/robots.txt"), ("library.example", "/lesson")],
    )


def test_gateway_rejects_retired_subscription_mode_without_network(tmp_path, wire):
    gateway = network_gateway.NetworkGateway(tmp_path)
    current = gateway.config()
    with pytest.raises(network_gateway.GatewayError, match="invalid_mode"):
        gateway.change(revision=current["revision"], mode="subscription")
    assert gateway.config() == current
    assert wire == ([], [])


def test_cloud_reranker_runs_through_pinned_transport(wire):
    result = rerank.probe_cloud_rerank("https://rank.example/v1/rerank", "fixture")
    assert result["ok"]
    assert wire == ([("rank.example", 443)], [("rank.example", "/v1/rerank")])
