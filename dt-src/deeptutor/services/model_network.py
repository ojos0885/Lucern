"""Per-provider outbound routes. Never writes process or system proxy settings."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import ipaddress
import secrets
import socket
from typing import Any
from urllib.parse import urlsplit
from urllib.request import getproxies


class ModelNetworkError(ValueError):
    """A route cannot be applied as requested; do not silently fall back."""


# R73 P0-4: Domestic LLM providers, Bilibili study CDN, and domestic HF mirror
# that should always connect directly when Smart Domestic Direct is active so a
# local/global overseas proxy never slows down or blocks Chinese services.
DOMESTIC_DIRECT_SUFFIXES: tuple[str, ...] = (
    "deepseek.com",
    "siliconflow.cn",
    "modelscope.cn",
    "bigmodel.cn",
    "aliyuncs.com",
    "moonshot.cn",
    "volces.com",
    "baidubce.com",
    "xf-yun.com",
    "minimaxi.com",
    "minimax.chat",
    "bilibili.com",
    "bilivideo.com",
    "bilivideo.cn",
    "hdslb.com",
    "acgvideo.com",
    "b23.tv",
    "hf-mirror.com",
)


def is_domestic_direct_host(host: str | None) -> bool:
    if not host:
        return False
    normalized = host.strip().lower().rstrip(".")
    if not normalized:
        return False
    return any(
        normalized == suffix or normalized.endswith("." + suffix)
        for suffix in DOMESTIC_DIRECT_SUFFIXES
    )


def is_loopback_host(host: str | None) -> bool:
    if not host:
        return False
    if host.lower().rstrip(".") == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
        mapped = getattr(address, "ipv4_mapped", None)
        return bool((mapped or address).is_loopback)
    except ValueError:
        return False


def normalize_model_network(value: Any) -> dict[str, str]:
    if value is None or value == {}:
        return {"mode": "inherit"}
    if not isinstance(value, dict) or set(value) - {"mode", "proxy_url"}:
        raise ModelNetworkError("Invalid model connection settings.")
    mode = value.get("mode", "inherit")
    if not isinstance(mode, str) or mode not in {"inherit", "direct", "proxy"}:
        raise ModelNetworkError("Choose inherit, direct, or a local HTTP proxy.")
    if mode != "proxy":
        return {"mode": mode}
    url = value.get("proxy_url", "")
    try:
        if not isinstance(url, str) or any(ch.isspace() for ch in url.strip()):
            raise ValueError
        parsed = urlsplit(url.strip())
        if (
            parsed.scheme != "http"
            or not is_loopback_host(parsed.hostname)
            or not parsed.port
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError
        host = parsed.hostname or ""
        if host.lower().rstrip(".") == "localhost":
            host = "127.0.0.1"
        authority = f"[{host}]" if ":" in host else host
        return {"mode": mode, "proxy_url": f"http://{authority}:{parsed.port}"}
    except (ValueError, TypeError):
        raise ModelNetworkError(
            "Enter a local HTTP or mixed proxy address, for example http://127.0.0.1:7897. "
            "Remote, authenticated, and SOCKS-only proxy addresses are not supported."
        ) from None


def model_route(base_url: str | None, value: Any = None) -> dict[str, str]:
    route = normalize_model_network(value)
    host = urlsplit(base_url or "").hostname
    if is_loopback_host(host):
        return {"mode": "direct"}
    if route["mode"] == "inherit":
        from deeptutor.services.network_gateway import get_network_gateway

        gateway = get_network_gateway()
        if is_domestic_direct_host(host) and gateway.smart_domestic_direct_enabled():
            return {"mode": "direct"}
        return gateway.route()
    return route


def validate_model_network_backend(binding: str, api_format: str, value: Any) -> dict[str, str]:
    from deeptutor.services.provider_registry import (
        effective_backend,
        find_by_name,
        retired_model_binding,
    )

    route = normalize_model_network(value)
    if route["mode"] != "inherit" and retired_model_binding(binding):
        raise ModelNetworkError("Select an API-key or local model before setting a network route.")
    backend = effective_backend(find_by_name(binding), api_format)
    if route["mode"] != "inherit" and backend not in {
        "openai_compat", "anthropic", "azure_openai"
    }:
        raise ModelNetworkError("This login or CLI provider manages its own network connection.")
    return route


def validate_catalog_model_network(catalog: dict) -> None:
    """Validate before persistence; old catalogs remain byte-for-byte unchanged."""
    sources = list(catalog.get("connections", []))
    for service in catalog.get("services", {}).values():
        if isinstance(service, dict):
            sources.extend(service.get("profiles", []))
    for source in sources:
        if isinstance(source, dict) and "llm_network" in source:
            validate_model_network_backend(
                str(source.get("binding") or source.get("provider") or "custom"),
                str(source.get("api_format") or "auto"), source["llm_network"],
            )


def _system_loopback_proxies() -> list[dict[str, str | int]]:
    found: list[dict[str, str | int]] = []
    try:
        proxies = getproxies()
    except Exception:
        return found
    for scheme in ("https", "http", "all"):
        raw = proxies.get(scheme)
        if not raw or not isinstance(raw, str):
            continue
        candidate_url = raw.strip()
        if "://" not in candidate_url:
            candidate_url = f"http://{candidate_url}"
        try:
            normalized = normalize_model_network({"mode": "proxy", "proxy_url": candidate_url})
            found.append({"proxy_url": normalized["proxy_url"], "application": "system-proxy"})
        except ModelNetworkError:
            continue
    return found


def _local_proxy_listeners() -> tuple[list[dict[str, str | int]], bool]:
    """Discover only OS-configured local loopback HTTP proxies (zero process/port scanning)."""
    candidates: dict[str, dict[str, str | int]] = {}
    for item in _system_loopback_proxies():
        candidates[str(item["proxy_url"])] = item
    return list(candidates.values())[:12], False


async def detect_local_model_proxies() -> dict:
    """On demand: verify HTTP forwarding against a temporary local-only origin.

    No subscription/configuration reads, external requests, or model invocation.
    Control API listeners fail this nonce test and are never offered as proxies.
    """
    import httpx

    candidates, partial = await asyncio.to_thread(_local_proxy_listeners)
    nonce = secrets.token_hex(16).encode("ascii")

    async def respond(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            request = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 2)
            if request.startswith(b"GET /" + nonce + b" HTTP/"):
                writer.write(b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: 32\r\n\r\n" + nonce)
                await writer.drain()
        except (TimeoutError, ConnectionError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            pass
        finally:
            writer.close()
            await writer.wait_closed()

    async with await asyncio.start_server(respond, "127.0.0.1", 0, limit=8192) as server:
        port = server.sockets[0].getsockname()[1]

        async def check(candidate: dict) -> dict | None:
            try:
                async with httpx.AsyncClient(
                    proxy=candidate["proxy_url"], trust_env=False, timeout=2, follow_redirects=False
                ) as client:
                    response = await client.get(f"http://127.0.0.1:{port}/{nonce.decode()}")
                    if response.status_code == 200 and response.content == nonce:
                        return {**candidate, "verified": True}
            except httpx.TimeoutException:
                # Some proxy rules refuse even a loopback origin. A listening core
                # port is a candidate, not proof of forwarding or model access.
                return {**candidate, "verified": False}
            except (httpx.HTTPError, OSError):
                pass
            return None

        results = await asyncio.gather(*(check(candidate) for candidate in candidates))
    return {
        "status": "partial" if partial else "checked",
        "candidates": [result for result in results if result],
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "scope": "local_forwarding_only",
    }
