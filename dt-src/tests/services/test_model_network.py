"""Real local sockets verify routing without an external request or billable model."""
import asyncio
from contextlib import contextmanager
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading

import pytest

from deeptutor.services.model_network import (
    ModelNetworkError, detect_local_model_proxies, model_route, normalize_model_network,
    validate_catalog_model_network, validate_model_network_backend,
)


@contextmanager
def endpoint():
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            calls.append((self.command, self.path, None))
            body = {"data": [{"id": "fixture-model"}]}
            self.reply(body)

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            calls.append((self.command, self.path, data))
            self.reply({"id": "fixture", "object": "chat.completion", "created": 1,
                        "model": "fixture-model", "choices": [{"index": 0,
                        "message": {"role": "assistant", "content": "route verified"},
                        "finish_reason": "stop"}], "usage": {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3}})

        def reply(self, data):
            body = json.dumps(data).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}', calls
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)


@pytest.mark.parametrize('value', [
    {'mode': 'proxy'}, {'mode': 'system'}, 'proxy', {'mode': 'direct', 'unexpected': True},
    {'mode': 'proxy', 'proxy_url': 'socks5://127.0.0.1:7897'},
    {'mode': 'proxy', 'proxy_url': 'https://127.0.0.1:7897'},
    {'mode': 'proxy', 'proxy_url': 'http://127.0.0.1:0'},
    {'mode': 'proxy', 'proxy_url': 'http://127.0.0.1:99999'},
    {'mode': 'proxy', 'proxy_url': 'http://example.com:7897'},
    {'mode': 'proxy', 'proxy_url': 'http://127.0.0.1:7897/subscription?token=secret'},
    {'mode': 'proxy', 'proxy_url': 'http://user:secret@127.0.0.1:7897'},
    {'mode': 'proxy', 'proxy_url': 'http://127.0.0.1:7897/#secret'},
])
def test_invalid_routes_fail_without_echoing_secrets(value):
    with pytest.raises(ModelNetworkError) as error:
        normalize_model_network(value)
    assert 'secret' not in str(error.value)


def test_existing_catalog_and_local_bypass():
    assert normalize_model_network(None) == {'mode': 'inherit'}
    assert normalize_model_network({'mode': 'direct', 'proxy_url': 'stale'}) == {'mode': 'direct'}
    route = normalize_model_network({'mode': 'proxy', 'proxy_url': 'http://localhost:7897/'})
    assert route == {'mode': 'proxy', 'proxy_url': 'http://127.0.0.1:7897'}
    for host in ['localhost', 'localhost.', '127.0.0.1', '127.0.0.5', '[::1]', '[::ffff:127.0.0.1]']:
        assert model_route(f'http://{host}:8000/v1', route) == {'mode': 'direct'}
    assert model_route('https://not-localhost.example', route) == route
    catalog = {'connections': [], 'services': {'llm': {'profiles': [{'id': 'legacy'}]}}}
    before = deepcopy(catalog)
    validate_catalog_model_network(catalog)
    assert catalog == before


@pytest.mark.parametrize('binding', ['github_copilot', 'claude_code', 'openai_codex', 'codebuddy'])
def test_unsupported_native_login_fails_explicitly(binding):
    assert validate_model_network_backend(binding, 'auto', None) == {'mode': 'inherit'}
    with pytest.raises(ModelNetworkError):
        validate_model_network_backend(binding, 'auto', {'mode': 'direct'})


@pytest.mark.asyncio
async def test_local_endpoint_bypasses_proxy_and_environment(monkeypatch):
    from deeptutor.services.llm.openai_http_client import build_openai_http_client
    from deeptutor.services.settings.provider_probe import probe_provider

    with endpoint() as (origin, origin_calls), endpoint() as (proxy, proxy_calls):
        monkeypatch.setenv('HTTP_PROXY', proxy)
        monkeypatch.setenv('HTTPS_PROXY', proxy)
        monkeypatch.setenv('ALL_PROXY', proxy)
        monkeypatch.setenv('NO_PROXY', '')
        route = {'mode': 'proxy', 'proxy_url': proxy}
        async with build_openai_http_client(base_url=origin, llm_network=route) as client:
            response = await client.get(origin+'/models')
            assert response.status_code == 200
            assert client.timeout.read == 600
            assert client.follow_redirects is False
        assert (await probe_provider('custom', origin, llm_network=route))['status'] == 'connected'
        assert len(origin_calls) == 2 and proxy_calls == []


@pytest.mark.asyncio
async def test_discovery_and_both_generation_paths_use_selected_proxy():
    from deeptutor.runtime.agentic.client import LLMClientConfig, _build_openai_client
    from deeptutor.services.llm.config import LLMConfig
    from deeptutor.services.llm.provider_factory import build_isolated_provider
    from deeptutor.services.settings.provider_probe import probe_provider
    from deeptutor.services.llm.cloud_provider import fetch_models

    with endpoint() as (proxy, calls):
        route = {'mode': 'proxy', 'proxy_url': proxy}
        url = 'http://nonexistent.deeptutor.invalid/v1'
        assert (await probe_provider('custom', url, 'fixture', llm_network=route))['status'] == 'connected'
        assert await fetch_models(url, 'fixture', 'custom', llm_network=route) == ['fixture-model']
        agentic = _build_openai_client(LLMClientConfig(
            binding='custom', model='fixture-model', api_key='fixture', base_url=url,
            wire_api='chat_completions', llm_network=route,
        ), disable_ssl_verify=False)
        service = build_isolated_provider(LLMConfig(
            model='fixture-model', api_key='fixture', base_url=url, binding='custom',
            provider_name='custom', wire_api='chat_completions', llm_network=route,
        ))
        try:
            first, second = await asyncio.gather(
                agentic.chat.completions.create(model='fixture-model', messages=[{'role':'user','content':'hello'}]),
                service._client.chat.completions.create(model='fixture-model', messages=[{'role':'user','content':'hello'}]),
            )
            assert first.choices[0].message.content == second.choices[0].message.content == 'route verified'
            assert len(calls) == 4
            assert all(path.startswith(url) for _, path, _ in calls)
            assert all('llm_network' not in (body or {}) for _, _, body in calls)
        finally:
            await agentic.close()
            await service.aclose()


@pytest.mark.asyncio
async def test_direct_does_not_inherit_proxy_and_failure_does_not_fallback(monkeypatch):
    import httpx
    from deeptutor.services.llm.openai_http_client import build_openai_http_client

    with endpoint() as (proxy, calls):
        monkeypatch.setenv('HTTP_PROXY', proxy)
        monkeypatch.setenv('NO_PROXY', '')
        async with build_openai_http_client(base_url='http://does-not-exist.invalid', llm_network={'mode':'direct'}, timeout=1) as client:
            with pytest.raises(httpx.HTTPError):
                await client.get('http://does-not-exist.invalid')
        assert not calls


def test_route_identity_is_in_the_shared_transport_pool():
    import httpx

    from deeptutor.services.llm.config import LLMConfig
    from deeptutor.services.llm.transport_pool import transport_identity

    cfg = LLMConfig(model="fixture", api_key="fixture", binding="custom", provider_name="custom")

    def key(route):
        return transport_identity(
            cfg, lib=httpx, base_url="https://example.invalid", network=route, insecure=False
        )

    assert key({"mode": "inherit"}) != key({"mode": "direct"})


@pytest.mark.asyncio
async def test_detector_rejects_nonproxy_listener(monkeypatch):
    from deeptutor.services import model_network
    with endpoint() as (control, _):
        monkeypatch.setattr(model_network, '_local_proxy_listeners', lambda: ([{'proxy_url': control, 'application':'fixture'}], False))
        result = await detect_local_model_proxies()
        assert result['status'] == 'checked'
        assert result['candidates'] == []
        assert result['scope'] == 'local_forwarding_only'


def test_linked_model_inherits_current_provider_route_and_clear():
    from deeptutor.services.config.provider_links import resolve_profile_provider
    route = {'mode':'proxy', 'proxy_url':'http://127.0.0.1:7897'}
    source = {'id':'c', 'provider':'custom', 'llm_network':route}
    catalog = {'connections':[source]}
    profile = {'id':'p', 'llm_network':{'mode':'direct'}}
    model = {'provider_ref':{'connection_id':'c'}}
    assert resolve_profile_provider(catalog, 'llm', profile, model)['llm_network'] == route
    source.pop('llm_network')
    assert resolve_profile_provider(catalog, 'task', profile, model)['llm_network'] == {}
