"""Validate outbound HTTP destinations and their resolved addresses."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

_BLOCKED_NETWORKS = [
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),  # link-local / cloud metadata
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("fd00:ec2::254/128"),
    ipaddress.ip_network("100.100.100.200/32"),
    ipaddress.ip_network("::/128"),  # link-local v6
]

# Additionally blocked for user-supplied URLs: everything that points back at
# the deployment itself or its private network.
_STRICT_EXTRA_NETWORKS = [
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("100.64.0.0/10"),  # carrier-grade NAT / tailscale
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),  # unique-local v6
]


def _normalize_addr(
    addr: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """Normalize IPv6-mapped IPv4 addresses (``::ffff:169.254.x.x``) to IPv4."""
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return addr.ipv4_mapped
    return addr


def _is_blocked(
    addr: ipaddress.IPv4Address | ipaddress.IPv6Address,
    *,
    strict: bool,
) -> bool:
    normalized = _normalize_addr(addr)
    networks = _BLOCKED_NETWORKS + (_STRICT_EXTRA_NETWORKS if strict else [])
    return any(normalized in net for net in networks)


def validate_mcp_url(
    url: str, *, strict: bool = False, trusted_origin: str | None = None
) -> tuple[bool, str]:
    """Validate a remote MCP server URL: scheme, hostname, resolved IPs.

    ``strict`` applies the self-service posture (see the module docstring): a
    user-supplied URL may not resolve to loopback or a private range.

    Returns ``(ok, error_message)``; ``error_message`` is empty when ok.
    """
    try:
        parsed = urlparse(url)
    except Exception as exc:
        return False, str(exc)

    if parsed.scheme not in ("http", "https"):
        return False, f"Only http/https allowed, got {parsed.scheme or 'none'!r}"
    try:
        _ = parsed.port
    except ValueError as exc:
        return False, str(exc)
    hostname = parsed.hostname
    if not hostname:
        return False, "Missing hostname"

    if parsed.username or parsed.password or parsed.fragment:
        return False, "MCP URLs must not contain embedded credentials or fragments"

    # R17-HIGH-03: Unify static hostname / percent-encoding / obfuscated IP / wildcard rebinding
    # / Fake-IP checks with `deeptutor.utils.net_guard` so strict MCP & paper_ingest callers
    # cannot be bypassed under RFC 2544 virtual TUN Fake-IP (`198.18.0.0/15`).
    from deeptutor.utils.net_guard import (
        _BLOCKED_HOSTNAMES,
        _BLOCKED_SUFFIXES,
        _FAKE_IP_PROXY_NET,
        _LOOPBACK_ALIAS_ROOTS,
        _extract_embedded_wildcard_ip,
        _is_forbidden_ip,
        _parse_obfuscated_ipv4,
    )

    host_norm = hostname.strip().rstrip(".").lower()
    if "%" in host_norm or "%" in (parsed.netloc or "").split("@")[-1]:
        return False, f"Blocked: percent-encoded hostname {hostname!r} is not allowed"

    private_allowed = trusted_origin is not None and mcp_origin(url) == trusted_origin
    # Always block cloud metadata hostnames regardless of strictness
    if host_norm in {
        "metadata.google.internal",
        "metadata.goog",
        "metadata.azure.internal",
        "instance-data",
        "metadata",
        "169.254.169.254",
    }:
        return False, f"Blocked: metadata hostname {hostname} is not allowed"

    if strict:
        blocked_by_suffix = (not private_allowed) and any(
            host_norm.endswith(sfx) for sfx in _BLOCKED_SUFFIXES
        )
        if (
            host_norm in _BLOCKED_HOSTNAMES
            or host_norm in _LOOPBACK_ALIAS_ROOTS
            or blocked_by_suffix
        ):
            return False, f"Blocked: internal/rebinding hostname {hostname} is not allowed"

        is_wildcard_ip_dns, embedded_ip = _extract_embedded_wildcard_ip(host_norm)
        if is_wildcard_ip_dns:
            if embedded_ip is None:
                return False, f"Blocked: unverified wildcard DNS rebinding host {hostname}"
            emb_norm = _normalize_addr(embedded_ip)
            approved_emb = private_allowed and any(emb_norm in net for net in _RFC1918)
            if _is_forbidden_ip(embedded_ip, allow_private=approved_emb):
                return (
                    False,
                    f"Blocked: wildcard DNS hostname {hostname} embeds disallowed IP {embedded_ip}",
                )

        # Reject literal or obfuscated IPv4/IPv6 (decimal 2130706433, octal 0177.0.0.1, hex 0x7f000001, 198.18.x.x)
        try:
            literal_ip: ipaddress.IPv4Address | ipaddress.IPv6Address | None = ipaddress.ip_address(
                host_norm
            )
        except ValueError:
            literal_ip = _parse_obfuscated_ipv4(host_norm)
        if literal_ip is not None:
            lit_norm = _normalize_addr(literal_ip)
            approved_lit = private_allowed and any(lit_norm in net for net in _RFC1918)
            if _is_blocked(literal_ip, strict=False) or (
                _is_forbidden_ip(literal_ip, allow_private=approved_lit, allow_fake_ip_dns=False)
            ):
                return (
                    False,
                    f"Blocked: literal/obfuscated address {hostname} ({literal_ip}) is disallowed",
                )
    else:
        is_wildcard_ip_dns, embedded_ip = False, None

    try:
        infos = socket.getaddrinfo(hostname, None, socket.AF_UNSPEC, socket.SOCK_STREAM)
    except socket.gaierror:
        return False, f"Cannot resolve hostname: {hostname}"

    resolved = False
    for info in infos:
        try:
            addr = ipaddress.ip_address(info[4][0])
        except ValueError:
            continue
        resolved = True
        normalized = _normalize_addr(addr)
        approved_rfc1918 = private_allowed and any(normalized in network for network in _RFC1918)
        # Under Fake-IP TUN (198.18.0.0/15), allow resolved Fake-IP ONLY for verified non-wildcard public domains
        is_fake_ip_res = (
            isinstance(normalized, ipaddress.IPv4Address) and normalized in _FAKE_IP_PROXY_NET
        )
        if strict and is_fake_ip_res and (is_wildcard_ip_dns and embedded_ip is None):
            return (
                False,
                f"Blocked: wildcard host {hostname} resolved via Fake-IP without public embedded IP",
            )
        if _is_blocked(addr, strict=False) or (
            _is_blocked(addr, strict=strict) and not approved_rfc1918
        ):
            return False, (
                f"Blocked: {hostname} resolves to a disallowed address ({addr}). "
                "A server you configure yourself must be reachable on the public internet."
                if strict
                else f"Blocked: {hostname} resolves to link-local/metadata address {addr}"
            )
    return (True, "") if resolved else (False, "No usable address resolved for this MCP host")


async def validate_mcp_url_async(
    url: str, *, strict: bool = False, trusted_origin: str | None = None
) -> tuple[bool, str]:
    """:func:`validate_mcp_url` off the event loop.

    The check resolves DNS with a blocking call, which on a slow or dead
    resolver stalls for seconds. On the event loop that is not one slow request
    — it is every request in the process, so any caller already inside async
    code uses this.
    """
    import asyncio

    return await asyncio.to_thread(
        validate_mcp_url, url, strict=strict, trusted_origin=trusted_origin
    )


__all__ = ["validate_mcp_url", "validate_mcp_url_async"]


_RFC1918 = tuple(
    ipaddress.ip_network(value) for value in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)


def mcp_origin(url: str) -> str:
    parsed = urlparse(url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise ValueError(
            "A trusted MCP origin must be an http(s) server without embedded credentials"
        )
    host = parsed.hostname.casefold().rstrip(".")
    if ":" in host:
        host = f"[{host}]"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    return f"{parsed.scheme}://{host}:{port}"
