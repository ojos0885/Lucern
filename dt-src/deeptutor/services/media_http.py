"""Shared network policy for configured media providers and their download URLs."""

from __future__ import annotations

import asyncio
import re
from urllib.parse import urljoin

import httpx

from deeptutor.services.generation_http import GenerationProviderError
from deeptutor.utils.pinned_http import (
    environment_proxy,
    pinned_async_client,
    resolve_addresses,
    validate_destination,
)

AUDIO_IMAGE_LIMIT = 25 * 1024 * 1024
VIDEO_LIMIT = 150 * 1024 * 1024
_REDIRECTS = {301, 302, 303, 307, 308}


def require_media_online():
    return None


def media_route(url):
    from deeptutor.services.network_gateway import application_http_options

    require_media_online()
    return application_http_options(url)


def sdk_proxy(url):
    options = media_route(url)
    if options.get("trust_env", True) and not options.get("proxy"):
        return environment_proxy(url)
    # edge-tts enables aiohttp trust_env internally. An explicit empty proxy
    # selects its direct connector without consulting ambient proxy settings.
    return options.get("proxy") or ""


async def pinned_websocket(ws_url):
    import aiohttp

    parsed = httpx.URL(ws_url)
    if parsed.scheme not in {"ws", "wss"}:
        raise httpx.RequestError("A WebSocket endpoint is required.")
    route = parsed.copy_with(scheme="https" if parsed.scheme == "wss" else "http")
    proxy = sdk_proxy(str(route)) or None
    addresses = await asyncio.to_thread(resolve_addresses, route, route)
    ip = addresses[0]

    async def refuse_redirect(session, context, params):
        raise aiohttp.ClientConnectionError("Speech WebSocket redirects are not allowed.")

    trace = aiohttp.TraceConfig()
    trace.on_request_redirect.append(refuse_redirect)
    return (
        str(parsed.copy_with(host=ip)),
        parsed.netloc.decode("ascii"),
        parsed.raw_host.decode("ascii"),
        proxy,
        trace,
    )


def media_client(config):
    require_media_online()
    return pinned_async_client(
        private_origin=config.base_url, route=media_route, timeout=config.request_timeout
    )


def validate_task_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,255}", value):
        raise GenerationProviderError("The provider returned an invalid task identifier.")
    return value


async def safe_download_media(client, url, kind):
    """Stream at most three public redirects without provider auth or cookies."""
    limit = VIDEO_LIMIT if kind == "video" else AUDIO_IMAGE_LIMIT
    for hop in range(4):
        require_media_online()
        validate_destination(url)
        # Build explicitly rather than merging the provider client's cookie jar or headers.
        request = httpx.Request(
            "GET",
            url,
            headers={"Accept-Encoding": "identity"},
            extensions={"public_destination": True},
        )
        response = await client.send(request, stream=True, auth=None, follow_redirects=False)
        try:
            if response.status_code in _REDIRECTS:
                location = response.headers.get("location")
                if not location or hop == 3:
                    raise httpx.RequestError("Media download exceeded its redirect limit.")
                url = urljoin(str(request.url), location)
                continue
            if not response.is_success:
                return httpx.Response(
                    response.status_code, headers=response.headers, request=request
                )
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise httpx.RequestError("Media download must use identity encoding.")
            declared = response.headers.get("content-length", "")
            if declared.isdecimal() and int(declared) > limit:
                raise httpx.RequestError(f"Media download exceeds the {limit // 1024**2} MB limit.")
            content = bytearray()
            async for chunk in response.aiter_bytes(chunk_size=65536):
                if len(content) + len(chunk) > limit:
                    raise httpx.RequestError(
                        f"Media download exceeds the {limit // 1024**2} MB limit."
                    )
                content.extend(chunk)
            return httpx.Response(
                response.status_code,
                headers=response.headers,
                content=bytes(content),
                request=request,
            )
        finally:
            await response.aclose()
    raise httpx.RequestError("Media download exceeded its redirect limit.")
