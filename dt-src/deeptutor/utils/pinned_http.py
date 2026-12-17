"""HTTP transports that connect to one validated IP while verifying the original origin."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.request import getproxies, proxy_bypass_environment

import httpx

from deeptutor.utils.net_guard import (
    _extract_embedded_wildcard_ip,
    _is_forbidden_ip,
    get_ssrf_policy,
    is_hard_blocked_metadata_ip,
    validate_outbound_url,
)

_PRIVATE_NETS = tuple(
    ipaddress.ip_network(cidr)
    for cidr in (
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "fc00::/7",
    )
)


class DestinationRejected(httpx.RequestError):
    """The destination could not be resolved or is outside the allowed network."""


def origin(url: str | httpx.URL) -> tuple[str, str, int]:
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL as exc:
        raise ValueError("An HTTP(S) origin is required.") from exc
    if parsed.scheme not in {"http", "https"} or not parsed.host or parsed.userinfo:
        raise ValueError("An HTTP(S) origin without embedded credentials is required.")
    return (
        parsed.scheme,
        parsed.raw_host.decode("ascii").lower(),
        parsed.port or (443 if parsed.scheme == "https" else 80),
    )


def validate_destination(url, private_origin=None):
    try:
        scheme, host, port = origin(url)
        policy = get_ssrf_policy()
        private = bool(private_origin) and (scheme, host, port) == origin(private_origin)
        if private and host != "localhost":
            try:
                ip = ipaddress.ip_address(host)
                if is_hard_blocked_metadata_ip(ip):
                    private = False
                else:
                    private = ip.is_loopback or any(ip in net for net in _PRIVATE_NETS)
            except ValueError:
                private = False
        if host != "localhost" or not private:
            validate_outbound_url(
                str(url),
                allowed_schemes=("http", "https"),
                allow_private=private,
                # Literal 198.18.x.x is never a valid pinned destination unless explicitly
                # enabled via policy AND never when only DNS Fake-IP is requested.
                allow_fake_ip=False,
                lan_whitelist=policy.lan_whitelist,
                resolve_dns=False,
            )
        return host, port, private
    except (ValueError, httpx.InvalidURL) as exc:
        raise DestinationRejected("The requested HTTP destination is not allowed.") from exc


def resolve_addresses(url, private_origin=None, *, allow_fake_ip_dns: bool | None = None):
    host, port, private = validate_destination(url, private_origin)
    policy = get_ssrf_policy()
    resolved_via_dns = False
    try:
        try:
            addresses = [ipaddress.ip_address(host)]
        except ValueError:
            records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            addresses = [
                ipaddress.ip_address(str(record[4][0]).split("%", 1)[0]) for record in records
            ]
            resolved_via_dns = True
    except (OSError, ValueError, TypeError, IndexError) as exc:
        raise DestinationRejected("The destination has no verifiable address.") from exc
    if not addresses:
        raise DestinationRejected("The destination has no verifiable address.")
    is_wildcard, embedded_ip = _extract_embedded_wildcard_ip(host)
    policy_fake_ip = policy.allow_proxy_fake_ip if allow_fake_ip_dns is None else bool(allow_fake_ip_dns)
    effective_fake_ip = bool(
        policy_fake_ip and resolved_via_dns and not (is_wildcard and embedded_ip is None)
    )
    for address in addresses:
        ip = getattr(address, "ipv4_mapped", None) or address
        if is_hard_blocked_metadata_ip(ip):
            raise DestinationRejected("The destination is outside the allowed network.")
        private_allowed = private and (ip.is_loopback or any(ip in net for net in _PRIVATE_NETS))
        if _is_forbidden_ip(
            ip,
            allow_private=private_allowed,
            allow_fake_ip_dns=effective_fake_ip,
            lan_whitelist=policy.lan_networks,
        ):
            raise DestinationRejected("The destination is outside the allowed network.")
    return tuple(dict.fromkeys(str(address) for address in addresses))


def environment_proxy(url):
    parsed = httpx.URL(url)
    proxies = getproxies()
    if proxy_bypass_environment(parsed.netloc.decode("ascii"), proxies):
        return None
    return proxies.get(parsed.scheme) or proxies.get("all")


class _TunnelTLS:
    """httpcore CONNECT uses the tunnel's IP as SNI. Bind TLS to the original host."""

    def __init__(self, context, host):
        self.context = context
        self.host = host

    def __getattr__(self, name):
        return getattr(self.context, name)

    def wrap_socket(self, *args, **kwargs):
        return self.context.wrap_socket(*args, **{**kwargs, "server_hostname": self.host})

    def wrap_bio(self, incoming, outgoing, server_side=False, server_hostname=None, session=None):
        return self.context.wrap_bio(incoming, outgoing, server_side, self.host, session)


def _wire_request(request, ip):
    headers = request.headers.copy()
    headers["Host"] = request.url.netloc.decode("ascii")
    return httpx.Request(
        request.method,
        request.url.copy_with(host=ip),
        headers=headers,
        stream=request.stream,
        extensions={**request.extensions, "sni_hostname": request.url.raw_host.decode("ascii")},
    )


def _transport_for(transports, factory, request, ip, options):
    proxy = options.get("proxy")
    trust_env = options.get("trust_env", True)
    if proxy is None and trust_env:
        proxy = environment_proxy(request.url)
    key = (origin(request.url), ip, proxy, trust_env)
    if key not in transports:
        settings = {"proxy": proxy, "trust_env": trust_env}
        if proxy and request.url.scheme == "https":
            from deeptutor.services.llm.openai_http_client import sanitize_invalid_ssl_env

            sanitize_invalid_ssl_env()
            host = request.url.raw_host.decode("ascii")
            settings["verify"] = _TunnelTLS(httpx.create_ssl_context(trust_env=True), host)
        transports[key] = factory(**settings)
    return transports[key]


class PinnedAsyncTransport(httpx.AsyncBaseTransport):
    def __init__(
        self,
        *,
        private_origin=None,
        route=None,
        factory=None,
        allow_fake_ip_dns: bool = False,
    ):
        self.private_origin = private_origin
        self.route = route or (lambda url: {})
        self.factory = factory or httpx.AsyncHTTPTransport
        self.allow_fake_ip_dns = bool(allow_fake_ip_dns)
        self.transports = {}

    async def handle_async_request(self, request):
        private_origin = (
            None if request.extensions.get("public_destination") else self.private_origin
        )
        allow_fake_ip_dns = (
            False if request.extensions.get("public_destination") else self.allow_fake_ip_dns
        )
        route_options = self.route(str(request.url))
        addresses = await (
            asyncio.to_thread(
                resolve_addresses,
                request.url,
                private_origin,
                allow_fake_ip_dns=True,
            )
            if allow_fake_ip_dns
            else asyncio.to_thread(resolve_addresses, request.url, private_origin)
        )
        for index, ip in enumerate(addresses):
            transport = _transport_for(self.transports, self.factory, request, ip, route_options)
            try:
                return await transport.handle_async_request(_wire_request(request, ip))
            except (httpx.ConnectError, httpx.ConnectTimeout):
                if index + 1 == len(addresses):
                    raise

    async def aclose(self):
        for transport in self.transports.values():
            await transport.aclose()


class PinnedTransport(httpx.BaseTransport):
    def __init__(
        self,
        *,
        private_origin=None,
        route=None,
        factory=None,
        allow_fake_ip_dns: bool = False,
    ):
        self.private_origin = private_origin
        self.route = route or (lambda url: {})
        self.factory = factory or httpx.HTTPTransport
        self.allow_fake_ip_dns = bool(allow_fake_ip_dns)
        self.transports = {}

    def handle_request(self, request):
        route_options = self.route(str(request.url))
        addresses = (
            resolve_addresses(request.url, self.private_origin, allow_fake_ip_dns=True)
            if self.allow_fake_ip_dns
            else resolve_addresses(request.url, self.private_origin)
        )
        for index, ip in enumerate(addresses):
            transport = _transport_for(self.transports, self.factory, request, ip, route_options)
            try:
                return transport.handle_request(_wire_request(request, ip))
            except (httpx.ConnectError, httpx.ConnectTimeout):
                if index + 1 == len(addresses):
                    raise

    def close(self):
        for transport in self.transports.values():
            transport.close()


def pinned_async_client(
    *,
    private_origin=None,
    route=None,
    allow_fake_ip_dns: bool = False,
    **kwargs,
):
    client = httpx.AsyncClient(
        trust_env=False,
        transport=PinnedAsyncTransport(
            private_origin=private_origin,
            route=route,
            allow_fake_ip_dns=allow_fake_ip_dns,
        ),
        **kwargs,
    )
    client.pins_destinations = True
    return client


def routed_public_client(*, timeout: float, transport: httpx.AsyncBaseTransport | None = None):
    """Use the configured outbound route and pin DNS on every production request."""
    from deeptutor.services.network_gateway import application_http_options

    if transport is not None:
        return httpx.AsyncClient(
            transport=transport, timeout=timeout, follow_redirects=False, trust_env=False
        )
    return pinned_async_client(timeout=timeout, follow_redirects=False, route=application_http_options)


def pinned_loopback_proxy_async_client(
    *,
    proxy_url: str,
    timeout: float = 180.0,
    **kwargs,
):
    """Build an async HTTP client bound strictly to a validated loopback proxy."""
    parsed = httpx.URL(proxy_url)
    host = parsed.raw_host.decode("ascii").lower() if parsed.raw_host else ""
    if (
        parsed.scheme not in {"http", "https", "socks5"}
        or not host
        or parsed.userinfo
    ):
        raise DestinationRejected(f"Proxy URL rejected: {proxy_url}")
    is_loopback = host == "localhost"
    if not is_loopback:
        try:
            is_loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            is_loopback = False
    if not is_loopback:
        raise DestinationRejected(f"Non-loopback proxy rejected: {proxy_url}")
    client = httpx.AsyncClient(
        proxy=proxy_url,
        trust_env=False,
        follow_redirects=False,
        timeout=timeout,
        **kwargs,
    )
    client.pins_destinations = True
    return client
