"""DuckDuckGo search provider (zero config)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..base import BaseSearchProvider
from ..types import Citation, SearchResult, WebSearchResponse
from . import register_provider


def _search_client(proxy: str | None, timeout: int, *, direct: bool = False):
    if not direct:
        from ddgs import DDGS

        return DDGS(proxy=proxy, timeout=timeout)

    # DDGS and primp both read environment proxies when constructed with None.
    # Clear only this instance's engines before any request; never change the
    # process environment or the library's classes/shared clients.
    from ddgs.ddgs import DDGS

    class DirectSearch(DDGS):
        def _get_engines(self, category, backend):
            engines = super()._get_engines(category, backend)
            for engine in engines:
                engine.http_client.client.proxy = None
            return engines

    client = DirectSearch(proxy=None, timeout=timeout)
    client._proxy = None
    return client


@register_provider("duckduckgo")
class DuckDuckGoProvider(BaseSearchProvider):
    """DuckDuckGo provider using `ddgs`."""

    description = "DuckDuckGo search (no API key required)"
    API_KEY_ENV_VARS = ()

    def search(
        self,
        query: str,
        max_results: int = 5,
        timeout: int = 20,
        **kwargs: Any,
    ) -> WebSearchResponse:
        from deeptutor.services.network_gateway import get_network_gateway

        count = max(1, min(int(max_results), 10))
        route = ({"mode": "proxy", "proxy_url": self._explicit_proxy}
                 if self._explicit_proxy is not None
                 else get_network_gateway().route(purpose="web"))
        ddgs = _search_client(route.get("proxy_url"), timeout, direct=route["mode"] == "direct")
        rows = list(ddgs.text(query, max_results=count) or [])
        citations: list[Citation] = []
        search_results: list[SearchResult] = []
        for idx, row in enumerate(rows, 1):
            title = str(row.get("title", ""))
            url = str(row.get("href", ""))
            snippet = str(row.get("body", ""))
            search_results.append(
                SearchResult(
                    title=title,
                    url=url,
                    snippet=snippet,
                    source="DuckDuckGo",
                )
            )
            citations.append(
                Citation(
                    id=idx,
                    reference=f"[{idx}]",
                    url=url,
                    title=title,
                    snippet=snippet,
                    source="DuckDuckGo",
                )
            )
        return WebSearchResponse(
            query=query,
            answer="",
            provider="duckduckgo",
            timestamp=datetime.now().isoformat(),
            model="duckduckgo",
            citations=citations,
            search_results=search_results,
            metadata={"finish_reason": "stop"},
        )
