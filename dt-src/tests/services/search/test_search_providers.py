"""Provider-level tests: the resolved search config must reach the HTTP call.

`web_search` hands every provider the same `max_results` / `proxy` knobs from the
active search profile. A provider that names its parameter differently silently
drops them, which is how Serper used to ignore both (it takes `num`, and never
passed `proxies`) and Jina used to return every result it got.
"""

from __future__ import annotations

from typing import Any

import pytest

from deeptutor.services.search.providers.serper import SerperProvider
from deeptutor.services.search.providers.tavily import TavilyProvider

PROXY = "http://127.0.0.1:7890"


class _FakeResponse:
    status_code = 200
    text = ""

    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def json(self) -> dict[str, Any]:
        return self._payload


@pytest.fixture
def calls(monkeypatch):
    """Capture requests made by any provider module."""
    captured: list[dict[str, Any]] = []
    payloads: dict[str, Any] = {
        "organic": [],
        "results": [],
        "web": {"results": []},
        "data": [],
    }

    def _record(method: str):
        def _call(url: str, **kwargs: Any) -> _FakeResponse:
            captured.append({"method": method, "url": url, **kwargs})
            return _FakeResponse(payloads)

        return _call

    for module in ("serper", "tavily"):
        target = f"deeptutor.services.search.providers.{module}.requests"

        class _FakeRequests:
            get = staticmethod(_record("GET"))
            post = staticmethod(_record("POST"))

        monkeypatch.setattr(target, _FakeRequests)
    return captured


def test_serper_maps_max_results_onto_num_and_honors_proxy(calls) -> None:
    provider = SerperProvider(api_key="k", proxy=PROXY)
    provider.search("q", max_results=3, proxy=PROXY)
    assert calls[-1]["json"]["num"] == 3
    assert calls[-1]["proxies"] == {"http": PROXY, "https": PROXY}


def test_serper_keeps_its_own_num_parameter(calls) -> None:
    provider = SerperProvider(api_key="k")
    provider.search("q", num=7)
    assert calls[-1]["json"]["num"] == 7
    assert "proxies" not in calls[-1]


def test_tavily_carries_the_shared_limit_and_proxy(calls) -> None:
    TavilyProvider(api_key="k", proxy=PROXY).search("q", max_results=3)
    assert calls[-1]["json"]["max_results"] == 3
    assert calls[-1]["proxies"] == {"http": PROXY, "https": PROXY}



def test_provider_metadata_comes_from_the_spec_table() -> None:
    from deeptutor.services.config import SEARCH_PROVIDERS

    for cls in (SerperProvider, TavilyProvider):
        spec = SEARCH_PROVIDERS[cls.name]
        assert cls.display_name == spec.label
        assert cls.requires_api_key == spec.requires_api_key
        assert cls.supports_answer == spec.supports_answer


# --------------------------------------------------------------------------
# Providers added on top of the original seven. Each names its result cap
# something different, so the shared-knob contract is where they break first.
# --------------------------------------------------------------------------

# One body that every new provider can parse to an empty result set, so a
# single fake response serves them all.
_EMPTY_BODY: dict[str, Any] = {
    "code": 200,  # bocha treats a non-2xx `code` inside a 200 as an error
    "success": True,  # firecrawl
    "data": {"webPages": {"value": []}, "web": []},  # bocha / firecrawl
    "search_result": [],  # zhipu
    "references": [],  # qianfan
    "pageItems": [],  # aliyun_iqs
    "output": [],  # doubao
}


def _limit_in_json(key: str):
    return lambda call: call["json"][key]


# (module, provider class, where the result cap lands in the request)
_NEW_PROVIDERS = [
    ("bocha", "BochaProvider", _limit_in_json("count")),
    ("zhipu", "ZhipuProvider", _limit_in_json("count")),
]


def _provider_class(module: str, name: str):
    import importlib

    return getattr(importlib.import_module(f"deeptutor.services.search.providers.{module}"), name)


@pytest.fixture
def new_calls(monkeypatch):
    """Capture requests made by any of the newly added provider modules."""
    captured: list[dict[str, Any]] = []

    def _record(method: str):
        def _call(url: str, **kwargs: Any) -> _FakeResponse:
            captured.append({"method": method, "url": url, **kwargs})
            return _FakeResponse(_EMPTY_BODY)

        return _call

    for module, _, _ in _NEW_PROVIDERS:

        class _FakeRequests:
            get = staticmethod(_record("GET"))
            post = staticmethod(_record("POST"))

        monkeypatch.setattr(f"deeptutor.services.search.providers.{module}.requests", _FakeRequests)
    return captured


@pytest.mark.parametrize(("module", "cls_name", "read_limit"), _NEW_PROVIDERS)
def test_new_providers_carry_max_results_and_proxy(module, cls_name, read_limit, new_calls) -> None:
    provider = _provider_class(module, cls_name)(api_key="k", proxy=PROXY)
    provider.search("q", max_results=3)

    call = new_calls[-1]
    assert call["proxies"] == {"http": PROXY, "https": PROXY}
    if read_limit is not None:
        assert read_limit(call) == 3


@pytest.mark.parametrize(("module", "cls_name", "_read_limit"), _NEW_PROVIDERS)
def test_new_provider_metadata_comes_from_the_spec_table(module, cls_name, _read_limit) -> None:
    from deeptutor.services.config import SEARCH_PROVIDERS

    cls = _provider_class(module, cls_name)
    spec = SEARCH_PROVIDERS[cls.name]
    assert cls.display_name == spec.label
    assert cls.requires_api_key == spec.requires_api_key
    assert cls.supports_answer == spec.supports_answer
    # None of these can quietly become DuckDuckGo: the China-hosted ones would
    # fall back onto a network where it is unreachable.
    assert spec.soft_fallback is False


@pytest.mark.parametrize(("module", "cls_name", "_read_limit"), _NEW_PROVIDERS)
def test_new_providers_accept_a_base_url_override(module, cls_name, _read_limit, new_calls) -> None:
    """A self-hosted gateway has to be reachable without patching the class."""
    provider = _provider_class(module, cls_name)(api_key="k")
    provider.search("q", base_url="https://gateway.example/search")
    assert new_calls[-1]["url"] == "https://gateway.example/search"


def test_bocha_surfaces_an_error_carried_inside_a_200(monkeypatch) -> None:
    class _FakeRequests:
        @staticmethod
        def post(url: str, **kwargs: Any) -> _FakeResponse:
            return _FakeResponse({"code": 403, "msg": "quota exhausted"})

    monkeypatch.setattr("deeptutor.services.search.providers.bocha.requests", _FakeRequests)

    from deeptutor.services.search.providers.bocha import BochaProvider

    with pytest.raises(Exception, match="quota exhausted"):
        BochaProvider(api_key="k").search("q")


# --------------------------------------------------------------------------
# Serply: one key, three Google verticals (web / news / scholar). It is a GET
# API, so the cap lands in `params`, and the news feed ignores `num` server-side.


def test_only_supported_search_providers_are_registered():
    from deeptutor.services.config.provider_runtime import DEPRECATED_SEARCH_PROVIDERS
    from deeptutor.services.search.providers import get_provider, list_providers

    assert set(list_providers()) == {"duckduckgo", "tavily", "serper", "zhipu", "bocha", "searxng"}
    for name in DEPRECATED_SEARCH_PROVIDERS:
        with pytest.raises(ValueError):
            get_provider(name)
