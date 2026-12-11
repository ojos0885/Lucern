"""One connection pool for model calls, independent of generation settings."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
from hashlib import sha256
import json
import threading
from typing import Any, Callable

_MAXSIZE = 16
_scope = ContextVar("model_transport", default=None)
_entries = OrderedDict()
_lock = threading.RLock()


def _fingerprint(value) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return sha256(encoded.encode("utf-8")).hexdigest()


@contextmanager
def pooled_model_transport(config):
    """Only runtime clients opt in. Diagnostic probes own their private connection."""
    marker = _scope.set(config)
    try:
        yield
    finally:
        _scope.reset(marker)


@dataclass(eq=False)
class _Entry:
    client: Any
    loop: asyncio.AbstractEventLoop
    traffic: Any
    active: int = 0
    retired: bool = False


def _schedule_close(entry):
    async def close():
        # A transport created on an event loop which has already exited may only
        # be partially closable by a later loop during application shutdown.
        with suppress(RuntimeError):
            await entry.client.aclose()

    if entry.loop.is_running():

        def start_close():
            entry.loop.create_task(close())

        entry.loop.call_soon_threadsafe(start_close)
    else:
        # Closed loops have no more requests. Close what their transport still permits.
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            with suppress(RuntimeError):
                asyncio.run(close())
        else:
            loop.create_task(close())


def _acquire(key, factory, controller_factory):
    with _lock:
        entry = _entries.get(key)
        if entry is None:
            entry = _Entry(factory(), key[0], controller_factory())
            _entries[key] = entry
        _entries.move_to_end(key)
        entry.active += 1
        if len(_entries) > _MAXSIZE:
            _, oldest = _entries.popitem(last=False)
            oldest.retired = True
            if not oldest.active:
                _schedule_close(oldest)
        return entry


def _release(entry):
    with _lock:
        entry.active -= 1
        if entry.retired and not entry.active:
            _schedule_close(entry)


def pool_size():
    with _lock:
        return len(_entries)


def reset_pool():
    with _lock:
        entries = tuple(_entries.values())
        _entries.clear()
        for entry in entries:
            entry.retired = True
            if not entry.active:
                _schedule_close(entry)


async def close_pool():
    # Active streamed responses retain their lease until the caller closes the body.
    current = asyncio.get_running_loop()
    local = []
    with _lock:
        for entry in _entries.values():
            entry.retired = True
            if not entry.active:
                if entry.loop is current:
                    local.append(entry)
                else:
                    _schedule_close(entry)
        _entries.clear()
    await asyncio.gather(*(entry.client.aclose() for entry in local), return_exceptions=True)


def transport_identity(config, *, lib, base_url, network, insecure):
    from deeptutor.services.network_gateway import gateway_fingerprint
    from deeptutor.services.provider_registry import effective_backend, find_by_name

    provider = getattr(config, "provider_name", None) or config.binding
    backend = effective_backend(
        find_by_name(provider) or find_by_name(config.binding), config.api_format
    )
    if provider == "openai" and config.api_version:
        backend = "azure_openai"
    return (
        (backend, lib.__name__),
        (base_url or "").rstrip("/"),
        config.api_version or "",
        _fingerprint(config.api_key),
        _fingerprint(config.extra_headers or {}),
        _fingerprint((network or {}, bool(insecure))),
        gateway_fingerprint(),
    )


def borrowed_http_client(
    *,
    lib,
    base_url,
    network,
    insecure,
    create_inner: Callable[[], Any],
    options: Callable[[], dict],
):
    """Each SDK owns its cookie jar and defaults. Only live HTTP connections are shared."""
    config = _scope.get()
    if config is None:
        return None
    from .traffic_control import TrafficController

    provider = getattr(config, "provider_name", None) or config.binding
    identity = transport_identity(
        config, lib=lib, base_url=base_url, network=network, insecure=insecure
    )
    concurrency = getattr(config, "max_concurrency", 20)
    rpm = getattr(config, "requests_per_minute", 600)

    def controller_factory():
        return TrafficController(provider, concurrency, rpm)

    async def release_response(response, entry):
        try:
            await response.aclose()
        finally:
            try:
                await entry.traffic.__aexit__(None, None, None)
            finally:
                _release(entry)

    class ResponseStream(lib.AsyncByteStream):
        def __init__(self, response, entry):
            self.response = response
            self.entry = entry

        async def __aiter__(self):
            async for chunk in self.response.aiter_raw():
                yield chunk

        async def aclose(self):
            entry, self.entry = self.entry, None
            if entry is not None:
                await release_response(self.response, entry)

    class Transport(lib.AsyncBaseTransport):
        async def handle_async_request(self, request):
            entry = _acquire(
                (asyncio.get_running_loop(), *identity), create_inner, controller_factory
            )
            try:
                await entry.traffic.__aenter__()
            except BaseException:
                _release(entry)
                raise
            try:
                response = await entry.client.send(
                    request, stream=True, auth=None, follow_redirects=False
                )
            except BaseException:
                try:
                    await entry.traffic.__aexit__(None, None, None)
                finally:
                    _release(entry)
                raise
            if response.is_stream_consumed:
                try:
                    headers = response.headers.copy()
                    headers.pop("content-encoding", None)
                    headers.pop("content-length", None)
                    return lib.Response(
                        response.status_code,
                        headers=headers,
                        extensions=response.extensions,
                        content=response.content,
                    )
                finally:
                    await release_response(response, entry)
            try:
                return lib.Response(
                    response.status_code,
                    headers=response.headers,
                    extensions=response.extensions,
                    stream=ResponseStream(response, entry),
                )
            except BaseException:
                await release_response(response, entry)
                raise

    return lib.AsyncClient(transport=Transport(), trust_env=False, **options())
