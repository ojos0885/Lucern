from __future__ import annotations

from typing import Any

import pytest
import pytest_asyncio

from deeptutor.services.llm import provider_factory
from deeptutor.services.llm.config import LLMConfig


class _FakeProvider:
    def __init__(self) -> None:
        self.generation: Any = None
        self.closed = 0

    async def aclose(self) -> None:
        self.closed += 1


def _config(**overrides: Any) -> LLMConfig:
    values = {
        "model": "test-model",
        "api_key": "secret",
        "base_url": "https://api.example.test/v1",
        "effective_url": "https://api.example.test/v1",
        "binding": "openai",
        "provider_name": "openai",
        "provider_mode": "standard",
        "extra_headers": {},
    }
    values.update(overrides)
    return LLMConfig(**values)


@pytest_asyncio.fixture(autouse=True)
async def _empty_pool():
    await provider_factory.close_runtime_provider_pool()
    yield
    await provider_factory.close_runtime_provider_pool()


def test_isolated_provider_disables_environment_setup_and_skips_pool(monkeypatch) -> None:
    captured: dict[str, Any] = {}
    provider = _FakeProvider()

    def _build(config: LLMConfig, *, configure_env: bool = True) -> _FakeProvider:
        captured["config"] = config
        captured["configure_env"] = configure_env
        return provider

    monkeypatch.setattr(provider_factory, "_build_runtime_provider", _build)

    result = provider_factory.build_isolated_provider(_config())

    assert result is provider
    assert captured["configure_env"] is False
    assert provider_factory.runtime_provider_pool_size() == 0


@pytest.mark.asyncio
async def test_generations_share_transport_but_not_headers_or_cookies():
    import httpx

    from deeptutor.runtime.agentic.client import LLMClientConfig
    from deeptutor.services.llm.transport_pool import borrowed_http_client, pooled_model_transport

    built = []
    seen = []

    async def handle(request):
        seen.append(request.headers.get("cookie"))
        return httpx.Response(200, json={"ok": True}, headers={"set-cookie": "request=first"})

    def inner():
        client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        built.append(client)
        return client

    def view(cfg):
        with pooled_model_transport(cfg):
            return borrowed_http_client(
                lib=httpx,
                base_url=cfg.base_url,
                network=cfg.llm_network,
                insecure=False,
                create_inner=inner,
                options=dict,
            )

    cfg = _config()
    agent = LLMClientConfig(
        binding="openai", api_key=cfg.api_key, model="new", base_url=cfg.base_url
    )
    async with view(cfg) as first, view(agent) as second:
        assert (await first.get(cfg.base_url)).json() == {"ok": True}
        await second.get(cfg.base_url)
        await first.get(cfg.base_url)
    assert seen == [None, None, "request=first"]
    assert len(built) == 1
    assert provider_factory.runtime_provider_pool_size() == 1
    await provider_factory.close_runtime_provider_pool()
    assert built[0].is_closed


@pytest.mark.asyncio
async def test_eviction_drains_streams_and_separates_credentials():
    import asyncio

    import httpx

    from deeptutor.services.llm.transport_pool import borrowed_http_client, pooled_model_transport

    class Body(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"complete"

    built = []

    async def handle(request):
        return httpx.Response(200, stream=Body())

    def inner():
        built.append(httpx.AsyncClient(transport=httpx.MockTransport(handle)))
        return built[-1]

    def view(key):
        cfg = _config(api_key=key)
        with pooled_model_transport(cfg):
            return borrowed_http_client(
                lib=httpx,
                base_url=cfg.base_url,
                network=cfg.llm_network,
                insecure=False,
                create_inner=inner,
                options=dict,
            )

    url = "https://example.test"
    async with view("key-0") as sdk, sdk.stream("GET", url) as response:
        for index in range(1, 17):
            async with view(f"key-{index}") as other:
                await other.get(url)
        assert provider_factory.runtime_provider_pool_size() == 16
        assert not built[0].is_closed
        assert await response.aread() == b"complete"
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    assert built[0].is_closed
    await provider_factory.close_runtime_provider_pool()
    assert all(inner.is_closed for inner in built)
