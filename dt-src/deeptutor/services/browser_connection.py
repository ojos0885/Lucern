"""Smart connection resolver, diagnostics, and 1-click auto-repair for Learning Browser.

Keeps ``NetworkGateway.route()`` invariants untouched for model/API traffic while giving
the desktop Learning Browser automatic dead-tunnel failover, local HTTP proxy discovery,
and interactive self-repair.
Never exposes proxy credentials, tokens, or remote node addresses in diagnostic payloads.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from typing import Literal
from urllib.parse import urlsplit
from urllib.request import getproxies

import httpx
from pydantic import BaseModel, Field, model_validator

from deeptutor.services.config.loader import get_runtime_settings_dir
from deeptutor.services.file_io import atomic_write_json
from deeptutor.services.network_gateway import NetworkGateway, get_network_gateway
from deeptutor.services.network_gateway_store import GatewayError

logger = logging.getLogger(__name__)

BrowserStrategy = Literal["auto", "app_gateway", "system", "direct", "local_proxy"]
DiagnosticStatus = Literal["ok", "warn", "error"]
OverallHealth = Literal["healthy", "degraded", "unreachable"]

# ADR-NET-001 D-NET-4: Zero unsolicited 12-port localhost scanning. Only inspect
# explicitly user-pinned ports or the OS/gateway configured loopback proxy.
COMMON_LOCAL_PROXY_PORTS: tuple[int, ...] = ()
_EXCLUDED_APP_PORTS: frozenset[int] = frozenset({8001, 3782, 3792, 3000, 3001})
_YOUTUBE_PROBE_URL = "https://www.youtube.com/"
_CACHE_TTL_SECONDS = 180.0


class BrowserDiagnosticCheck(BaseModel):
    id: Literal["backend_auth", "gateway_service", "local_proxy", "youtube_reachability"]
    status: DiagnosticStatus
    latency_ms: int | None = None
    detail_code: str


class BrowserDiagnosticsResponse(BaseModel):
    overall: OverallHealth
    strategy: BrowserStrategy
    active_route: Literal["system_proxy", "local_proxy", "direct"]
    active_port: int | None = None
    fallback_active: bool = False
    latency_ms: int | None = None
    error_code: str | None = None
    local_proxy_ports: list[int] = Field(default_factory=list)
    system_proxy_configured: bool = False
    gateway_mode: Literal["inherit", "direct", "local_proxy", "smart_domestic_direct"]
    checks: list[BrowserDiagnosticCheck] = Field(default_factory=list)


class BrowserRepairRequest(BaseModel):
    target_url: str = Field(default="", max_length=2048)
    strategy: BrowserStrategy | None = None
    local_port: int | None = Field(default=None, ge=1024, le=65535)

    @model_validator(mode="after")
    def validate_local_proxy(self):
        if self.strategy == "local_proxy" and self.local_port is None:
            raise ValueError("local_proxy requires local_port")
        return self


class BrowserRepairResponse(BaseModel):
    repaired: bool
    actions_taken: list[str] = Field(default_factory=list)
    diagnostics: BrowserDiagnosticsResponse


_route_cache: dict[str, tuple[float, dict]] = {}


def _prefs_path():
    return get_runtime_settings_dir() / "browser-connection.json"


def load_browser_preferences() -> dict:
    path = _prefs_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    strategy = raw.get("strategy")
    if strategy not in {"auto", "app_gateway", "system", "direct", "local_proxy"}:
        strategy = "auto"
    local_port = raw.get("local_port")
    if not isinstance(local_port, int) or not (1024 <= local_port <= 65535):
        local_port = None
    if strategy == "local_proxy" and local_port is None:
        strategy = "auto"
    return {"version": 1, "strategy": strategy, "local_port": local_port}


def save_browser_preferences(strategy: BrowserStrategy, local_port: int | None = None) -> dict:
    prefs = {
        "version": 1,
        "strategy": strategy,
        "local_port": local_port if (local_port and 1024 <= local_port <= 65535) else None,
    }
    path = _prefs_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, prefs)
    clear_browser_route_cache()
    return prefs


def clear_browser_route_cache() -> None:
    _route_cache.clear()


def _system_proxy_url() -> str | None:
    proxies = getproxies()
    candidate = (proxies.get("https") or proxies.get("http") or "").strip()
    if not candidate:
        return None
    if "://" not in candidate:
        candidate = "http://" + candidate
    return candidate


async def _is_loopback_port_open(port: int) -> bool:
    try:
        _reader, writer = await asyncio.wait_for(
            asyncio.open_connection("127.0.0.1", port),
            timeout=0.18,
        )
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return True
    except Exception:
        return False


async def detect_local_proxy_ports(
    gateway: NetworkGateway | None = None,
    extra_port: int | None = None,
) -> list[int]:
    """ADR-NET-001 D-NET-4: Check only explicitly configured proxy ports (no 12-port scan)."""
    excluded = set(_EXCLUDED_APP_PORTS)
    candidates: list[int] = []
    if extra_port and 1024 <= extra_port <= 65535 and extra_port not in excluded:
        candidates.append(extra_port)
    sys_url = _system_proxy_url()
    if sys_url:
        sys_parsed = urlsplit(sys_url)
        if (
            sys_parsed.hostname in {"127.0.0.1", "localhost", "::1"}
            and sys_parsed.port
            and 1024 <= sys_parsed.port <= 65535
            and sys_parsed.port not in excluded
            and sys_parsed.port not in candidates
        ):
            candidates.append(sys_parsed.port)
    if gateway is not None:
        try:
            route = gateway.route(purpose="web")
            if route.get("mode") == "proxy" and route.get("proxy_url"):
                gw_parsed = urlsplit(str(route["proxy_url"]))
                if (
                    gw_parsed.hostname in {"127.0.0.1", "localhost", "::1"}
                    and gw_parsed.port
                    and 1024 <= gw_parsed.port <= 65535
                    and gw_parsed.port not in excluded
                    and gw_parsed.port not in candidates
                ):
                    candidates.append(gw_parsed.port)
        except Exception:
            pass
    if not candidates:
        return []
    results = await asyncio.gather(*(_is_loopback_port_open(p) for p in candidates))
    return [port for port, open_ok in zip(candidates, results, strict=False) if open_ok]


async def probe_youtube_route(
    mode: Literal["direct", "system", "proxy"],
    proxy_url: str | None = None,
    *,
    timeout_seconds: float = 5.5,
) -> tuple[bool, int, str]:
    """Verify real HTTPS HTML payload delivery from YouTube over the exact candidate route."""
    started = time.monotonic()
    effective_proxy: str | None = None
    if mode == "proxy":
        effective_proxy = proxy_url
    elif mode == "system":
        effective_proxy = _system_proxy_url()

    timeout = httpx.Timeout(timeout_seconds, connect=min(3.5, timeout_seconds))
    try:
        # httpx timeouts apply per network operation. Bound the whole probe too,
        # including redirects and a peer that keeps dribbling an incomplete body.
        async with asyncio.timeout(timeout_seconds), httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=True,
            trust_env=False,
            proxy=effective_proxy,
        ) as client:
            async with client.stream(
                "GET",
                _YOUTUBE_PROBE_URL,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                    ),
                    "Accept": "text/html,application/xhtml+xml",
                },
            ) as response:
                chunk = bytearray()
                async for part in response.aiter_bytes(chunk_size=2048):
                    chunk.extend(part[:65536 - len(chunk)])
                    if len(chunk) >= 65536:
                        break
                elapsed_ms = max(1, round((time.monotonic() - started) * 1000))
                if response.status_code == 407:
                    return False, elapsed_ms, "proxy_auth_failed"
                if not 200 <= response.status_code < 300:
                    return False, elapsed_ms, f"http_{response.status_code}"
                # A captive portal, sign-in redirect, JSON or bot challenge is
                # transport reachability, not a usable YouTube page.
                if (
                    response.url.scheme != "https"
                    or response.url.host not in {"www.youtube.com", "youtube.com", "m.youtube.com"}
                    or response.url.path.startswith("/sorry")
                ):
                    return False, elapsed_ms, "redirected"
                if response.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "text/html":
                    return False, elapsed_ms, "unexpected_response"
                body = chunk.decode("utf-8", errors="replace").lower()
                if any(marker in body for marker in ("g-recaptcha", "unusual traffic", "verify you are human")):
                    return False, elapsed_ms, "access_challenge"
                if not re.search(r"<title[^>]*>\s*youtube\s*</title>", body) or not any(
                    marker in body for marker in ("ytinitialdata", "ytcfg.set(", "<ytd-app")
                ):
                    return False, elapsed_ms, "unexpected_response"
                return True, elapsed_ms, "ok"
    except (TimeoutError, httpx.TimeoutException):
        elapsed_ms = max(1, round((time.monotonic() - started) * 1000))
        return False, elapsed_ms, "timeout"
    except httpx.ProxyError:
        elapsed_ms = max(1, round((time.monotonic() - started) * 1000))
        return False, elapsed_ms, "proxy_error"
    except httpx.ConnectError:
        elapsed_ms = max(1, round((time.monotonic() - started) * 1000))
        return False, elapsed_ms, "connect_error"
    except Exception:
        elapsed_ms = max(1, round((time.monotonic() - started) * 1000))
        return False, elapsed_ms, "network_error"


def _primary_candidate_for_gateway(
    gateway: NetworkGateway,
    gateway_mode: str,
) -> tuple[Literal["system_proxy", "local_proxy", "direct"], dict] | None:
    if gateway_mode in {"local_proxy", "smart_domestic_direct"}:
        route = gateway.route(purpose="web")
        if route["mode"] == "proxy":
            return "local_proxy", route
    if gateway_mode in {"inherit", "smart_domestic_direct"}:
        sys_proxy = _system_proxy_url()
        if sys_proxy:
            return "system_proxy", {"mode": "proxy", "proxy_url": sys_proxy}
        return "system_proxy", {"mode": "system"}
    return "direct", {"mode": "direct"}


def _cache_key(gateway: NetworkGateway, prefs: dict) -> str:
    # A system proxy or gateway authentication token can change without a
    # settings revision. Never reuse a route from another runtime/root.
    identity = [
        str(_prefs_path().resolve()),
        str(gateway.store.root.resolve()),
        gateway.fingerprint(),
        _system_proxy_url(),
        prefs["strategy"],
        prefs.get("local_port"),
    ]
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def _domestic_lecture(url: str) -> bool:
    from deeptutor.services.model_network import is_domestic_direct_host

    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    if not host:
        return False
    # D-VID-2: .cn / .edu.cn domains default to domestic direct routing
    if host.endswith(".cn") or host.endswith(".edu.cn"):
        return True
    domestic_sites = (
        "icourse163.org",
        "study.163.com",
        "open.163.com",
        "xuetangx.com",
        "chaoxing.com",
        "pan.baidu.com",
        "yun.baidu.com",
        "pan.quark.cn",
        "drive.quark.cn",
        "yuketang.cn",
        "rainclassroom.com",
        "smartedu.cn",
    )
    return is_domestic_direct_host(host) or any(
        host == site or host.endswith("." + site) for site in domestic_sites
    )


async def probe_target_route(
    target_url: str,
    mode: Literal["direct", "system", "proxy"],
    proxy_url: str | None = None,
    *,
    timeout_seconds: float = 5.5,
) -> tuple[bool, int, str]:
    """Neutral HTTPS reachability probe for the current learning target origin (D-NET-4)."""
    parsed = urlsplit(target_url or "")
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host or host in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}:
        return await probe_youtube_route(mode, proxy_url, timeout_seconds=timeout_seconds)
    if parsed.scheme != "https":
        return await probe_youtube_route(mode, proxy_url, timeout_seconds=timeout_seconds)
    probe_url = f"https://{host}/"
    started = time.monotonic()
    effective_proxy: str | None = (
        proxy_url if mode == "proxy" else (_system_proxy_url() if mode == "system" else None)
    )
    timeout = httpx.Timeout(timeout_seconds, connect=min(3.5, timeout_seconds))
    try:
        async with asyncio.timeout(timeout_seconds), httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=True,
            trust_env=False,
            proxy=effective_proxy,
        ) as client:
            resp = await client.head(probe_url)
            if resp.status_code == 405:
                resp = await client.get(probe_url)
            elapsed_ms = max(1, round((time.monotonic() - started) * 1000))
            if resp.status_code == 407:
                return False, elapsed_ms, "proxy_auth_failed"
            if 200 <= resp.status_code < 400:
                return True, elapsed_ms, "ok"
            return False, elapsed_ms, f"http_{resp.status_code}"
    except (TimeoutError, httpx.TimeoutException):
        return False, max(1, round((time.monotonic() - started) * 1000)), "timeout"
    except httpx.ProxyError:
        return False, max(1, round((time.monotonic() - started) * 1000)), "proxy_error"
    except httpx.ConnectError:
        return False, max(1, round((time.monotonic() - started) * 1000)), "connect_error"
    except Exception:
        return False, max(1, round((time.monotonic() - started) * 1000)), "network_error"


async def resolve_browser_connection(*, refresh: bool = False, target_url: str = "") -> dict:
    """Resolve the active connection config for Electron's Learning Browser."""
    if _domestic_lecture(target_url):
        return {
            "mode": "direct",
            "active_route": "direct",
            "fallback_active": False,
            "strategy": "direct",
        }
    gateway = get_network_gateway()
    prefs = load_browser_preferences()
    strategy: BrowserStrategy = prefs["strategy"]
    local_port: int | None = prefs.get("local_port")
    key = _cache_key(gateway, prefs)

    if not refresh and key in _route_cache:
        cached_at, cached_payload = _route_cache[key]
        if time.monotonic() - cached_at < _CACHE_TTL_SECONDS:
            return dict(cached_payload)

    gateway_mode = (await asyncio.to_thread(gateway.config))["mode"]

    if strategy == "direct":
        payload = {
            "mode": "direct",
            "active_route": "direct",
            "fallback_active": False,
            "strategy": strategy,
        }
        _route_cache[key] = (time.monotonic(), payload)
        return dict(payload)

    if strategy == "system":
        sys_proxy = _system_proxy_url()
        payload = (
            {
                "mode": "proxy",
                "proxy_url": sys_proxy,
                "active_route": "system_proxy",
                "fallback_active": False,
                "strategy": strategy,
            }
            if sys_proxy
            else {
                "mode": "system",
                "active_route": "system_proxy",
                "fallback_active": False,
                "strategy": strategy,
            }
        )
        _route_cache[key] = (time.monotonic(), payload)
        return dict(payload)

    if strategy == "local_proxy" and local_port:
        open_ports = await detect_local_proxy_ports(gateway, extra_port=local_port)
        if local_port in open_ports:
            payload = {
                "mode": "proxy",
                "proxy_url": f"http://127.0.0.1:{local_port}",
                "active_route": "local_proxy",
                "active_port": local_port,
                "fallback_active": False,
                "strategy": strategy,
            }
            _route_cache[key] = (time.monotonic(), payload)
            return dict(payload)
        # Pinning a route must not silently send traffic over direct/system.
        raise GatewayError("local_proxy_unavailable")

    if strategy == "app_gateway":
        primary = await asyncio.to_thread(_primary_candidate_for_gateway, gateway, gateway_mode)
        if primary is None:
            raise GatewayError("gateway_not_running")
        route_kind, route_cfg = primary
        payload = {
            **route_cfg,
            "active_route": route_kind,
            "fallback_active": False,
            "strategy": strategy,
        }
        _route_cache[key] = (time.monotonic(), payload)
        return dict(payload)

    # Smart "auto" mode: verify primary route and fall back seamlessly if primary is dead/stalled
    # (including upgraded installs whose retired legacy gateway.json has mode="managed" without a local proxy URL).
    primary_error: str | None = None
    try:
        primary = await asyncio.to_thread(_primary_candidate_for_gateway, gateway, gateway_mode)
    except GatewayError as exc:
        primary = None
        primary_error = str(exc)
    local_ports = await detect_local_proxy_ports(gateway, extra_port=local_port)
    sys_proxy = _system_proxy_url()

    candidates: list[
        tuple[Literal["system_proxy", "local_proxy", "direct"], dict, int | None, bool]
    ] = []
    seen_signatures: set[tuple[str, str]] = set()

    def _add_candidate(
        kind: Literal["system_proxy", "local_proxy", "direct"],
        cfg: dict,
        port: int | None,
        is_fallback: bool,
    ) -> None:
        sig = (cfg["mode"], cfg.get("proxy_url") or "")
        if sig in seen_signatures:
            return
        seen_signatures.add(sig)
        candidates.append((kind, cfg, port, is_fallback))

    if primary is not None:
        _add_candidate(
            primary[0],
            primary[1],
            urlsplit(primary[1].get("proxy_url", "")).port if primary[0] == "local_proxy" else None,
            False,
        )

    is_fallback = primary is not None or primary_error is not None
    # Fallback candidates: OS direct/TUN, OS system proxy, and configured local loopback proxy ports.
    _add_candidate("direct", {"mode": "direct"}, None, is_fallback)
    if sys_proxy:
        _add_candidate("system_proxy", {"mode": "proxy", "proxy_url": sys_proxy}, None, is_fallback)
    for port in local_ports[:4]:
        _add_candidate(
            "local_proxy",
            {"mode": "proxy", "proxy_url": f"http://127.0.0.1:{port}"},
            port,
            is_fallback,
        )

    probe_results = await asyncio.gather(
        *(
            probe_target_route(
                target_url,
                cfg["mode"],
                cfg.get("proxy_url"),
                timeout_seconds=5.5,
            )
            for kind, cfg, _port, _fb in candidates
        )
    )

    healthy = [(idx, res[1]) for idx, res in enumerate(probe_results) if res[0]]
    healthy.sort(key=lambda item: item[1])

    # Prefer primary if it succeeded promptly; if primary failed or is severely stalled (>1.2s slower than fallback), fail over.
    chosen_idx: int | None = None
    if probe_results and probe_results[0][0] and not candidates[0][3]:
        primary_ms = probe_results[0][1]
        fastest_idx, fastest_ms = healthy[0]
        if fastest_idx != 0 and primary_ms > 3000 and fastest_ms + 1200 < primary_ms:
            chosen_idx = fastest_idx
        else:
            chosen_idx = 0
    elif healthy:
        chosen_idx = healthy[0][0]

    if chosen_idx is not None:
        kind, cfg, port, is_fb = candidates[chosen_idx]
        payload = {
            **cfg,
            "active_route": kind,
            "fallback_active": is_fb,
            "strategy": strategy,
        }
        payload["youtube_probe"] = probe_results[chosen_idx]
        if port is not None:
            payload["active_port"] = port
        _route_cache[key] = (time.monotonic(), payload)
        return dict(payload)

    # If every candidate failed (e.g. offline), return primary or system without caching failure.
    if primary is not None:
        return {
            **primary[1],
            "youtube_probe": probe_results[0],
            "active_route": primary[0],
            "fallback_active": False,
            "strategy": strategy,
        }
    return {
        "mode": "system",
        "active_route": "system_proxy",
        "fallback_active": False,
        "strategy": strategy,
    }


async def diagnose_browser_connection(
    *, refresh: bool = True, target_url: str = ""
) -> BrowserDiagnosticsResponse:
    """Run an end-to-end 4-step health check for the Learning Browser without exposing secrets."""
    gateway = get_network_gateway()
    prefs = load_browser_preferences()
    strategy: BrowserStrategy = prefs["strategy"]
    gateway_mode = (await asyncio.to_thread(gateway.config))["mode"]
    local_ports = await detect_local_proxy_ports(gateway, extra_port=prefs.get("local_port"))
    sys_proxy = _system_proxy_url()

    checks: list[BrowserDiagnosticCheck] = [
        BrowserDiagnosticCheck(id="backend_auth", status="ok", latency_ms=1, detail_code="ok"),
    ]

    try:
        resolved = await resolve_browser_connection(refresh=refresh, target_url=target_url)
    except GatewayError as exc:
        resolved = {
            "mode": "direct",
            "active_route": "local_proxy",
            "active_port": prefs.get("local_port") if strategy == "local_proxy" else None,
            "fallback_active": False,
            "strategy": strategy,
            "_gateway_error": str(exc),
        }

    active_route = resolved.get("active_route", "direct")
    active_port = resolved.get("active_port")
    fallback_active = bool(resolved.get("fallback_active"))

    domestic = _domestic_lecture(target_url)
    if domestic:
        yt_ok, yt_ms, yt_code = True, None, ""
    elif "_gateway_error" in resolved:
        yt_ok, yt_ms, yt_code = False, None, resolved["_gateway_error"]
    elif "youtube_probe" in resolved:
        yt_ok, yt_ms, yt_code = resolved["youtube_probe"]
    else:
        yt_ok, yt_ms, yt_code = await probe_target_route(
            target_url,
            resolved["mode"],
            resolved.get("proxy_url"),
        )

    checks.append(
        BrowserDiagnosticCheck(
            id="gateway_service",
            status="error" if "_gateway_error" in resolved else "ok",
            detail_code=resolved.get("_gateway_error") or f"{gateway_mode}_mode",
        )
    )

    if sys_proxy:
        checks.append(
            BrowserDiagnosticCheck(
                id="local_proxy",
                status="ok",
                detail_code="system_proxy_detected",
            )
        )
    elif local_ports:
        checks.append(
            BrowserDiagnosticCheck(
                id="local_proxy",
                status="ok",
                detail_code="local_ports_detected",
            )
        )
    else:
        checks.append(
            BrowserDiagnosticCheck(
                id="local_proxy",
                status="ok" if yt_ok else "warn",
                detail_code="tun_or_direct_active" if yt_ok else "no_local_proxy_detected",
            )
        )

    if not domestic:
        checks.append(
            BrowserDiagnosticCheck(
                id="youtube_reachability",
                status="ok" if yt_ok else "error",
                latency_ms=yt_ms,
                detail_code="youtube_ok" if yt_ok else f"youtube_{yt_code}",
            )
        )

    overall: OverallHealth
    if yt_ok and not fallback_active:
        overall = "healthy"
    elif yt_ok and fallback_active:
        overall = "degraded"
    else:
        overall = "unreachable"

    return BrowserDiagnosticsResponse(
        overall=overall,
        strategy=strategy,
        active_route=active_route,
        active_port=active_port,
        fallback_active=fallback_active,
        latency_ms=yt_ms if yt_ok else None,
        error_code=None if yt_ok else yt_code,
        local_proxy_ports=local_ports,
        system_proxy_configured=bool(sys_proxy),
        gateway_mode=gateway_mode,
        checks=checks,
    )


async def repair_browser_connection(
    *,
    target_url: str = "",
    strategy: BrowserStrategy | None = None,
    local_port: int | None = None,
) -> BrowserRepairResponse:
    """Apply the selected browser strategy and check its available routes."""
    actions: list[str] = []
    clear_browser_route_cache()

    prefs = load_browser_preferences()
    target_strategy: BrowserStrategy = strategy or prefs["strategy"]
    if strategy is not None:
        if strategy == "local_proxy" and local_port is None:
            raise GatewayError("local_proxy_port_required")
        save_browser_preferences(target_strategy, local_port)
        actions.append(f"applied_strategy_{target_strategy}")

    diagnostics = await diagnose_browser_connection(refresh=True, target_url=target_url)
    if diagnostics.overall in {"healthy", "degraded"}:
        if diagnostics.fallback_active:
            if diagnostics.active_route == "direct":
                actions.append("switched_to_direct_tunnel")
            elif diagnostics.active_route == "local_proxy":
                actions.append("adopted_local_proxy")
            elif diagnostics.active_route == "system_proxy":
                actions.append("adopted_system_proxy")
        elif not actions:
            actions.append("verified_route_healthy")

    return BrowserRepairResponse(
        repaired=diagnostics.overall in {"healthy", "degraded"},
        actions_taken=actions,
        diagnostics=diagnostics,
    )
