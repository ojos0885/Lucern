"""Validate outbound HTTP destinations and their resolved addresses."""

from __future__ import annotations

from collections.abc import Iterable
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
    ipaddress.ip_network("198.18.0.0/15"),  # RFC 2544 / Fake-IP TUN (opt-in via toggle)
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
    allow_fake_ip: bool = False,
    lan_networks: Iterable[ipaddress.IPv4Network | ipaddress.IPv6Network] = (),
) -> bool:
    from deeptutor.utils.net_guard import (
        _FAKE_IP_PROXY_NET,
        is_hard_blocked_metadata_ip,
        is_ip_in_lan_whitelist,
    )

    normalized = _normalize_addr(addr)
    # Permanent hard-block on cloud metadata & link-local ranges — NEVER bypassable.
    if is_hard_blocked_metadata_ip(normalized) or any(
        normalized.version == net.version and normalized in net for net in _BLOCKED_NETWORKS
    ):
        return True
    if not strict:
        return False
    if (
        allow_fake_ip
        and isinstance(normalized, ipaddress.IPv4Address)
        and normalized in _FAKE_IP_PROXY_NET
    ):
        return False
    if lan_networks and is_ip_in_lan_whitelist(normalized, lan_networks):
        return False
    return any(
        normalized.version == net.version and normalized in net for net in _STRICT_EXTRA_NETWORKS
    )


def validate_mcp_url(
    url: str,
    *,
    strict: bool = False,
    trusted_origin: str | None = None,
    allow_fake_ip: bool | None = None,
    lan_whitelist: Iterable[str] | None = None,
) -> tuple[bool, str]:
    """Validate a remote MCP server URL: scheme, hostname, resolved IPs.

    ``strict`` applies the self-service posture (see the module docstring): a
    user-supplied URL may not resolve to loopback or a private range unless
    explicitly permitted by ``trusted_origin``, the Fake-IP proxy toggle
    (``198.18.0.0/15``), or the LAN IP/CIDR whitelist. Cloud metadata endpoints
    are permanently hard-blocked regardless of any toggle or whitelist.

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
        get_ssrf_policy,
        is_hard_blocked_metadata_hostname,
        is_hard_blocked_metadata_ip,
        parse_lan_whitelist_networks,
    )

    host_norm = hostname.strip().rstrip(".").lower()
    if "%" in host_norm or "%" in (parsed.netloc or "").split("@")[-1]:
        return False, f"Blocked: percent-encoded hostname {hostname!r} is not allowed"

    private_allowed = trusted_origin is not None and mcp_origin(url) == trusted_origin
    # Always block cloud metadata hostnames regardless of strictness or policy toggles.
    if is_hard_blocked_metadata_hostname(host_norm):
        return False, f"Blocked: metadata hostname {hostname} is not allowed"

    policy = get_ssrf_policy() if (allow_fake_ip is None or lan_whitelist is None) else None
    effective_allow_fake_ip = (
        policy.allow_proxy_fake_ip if allow_fake_ip is None and policy is not None else bool(allow_fake_ip)
    )
    effective_lan_nets = (
        policy.lan_networks
        if lan_whitelist is None and policy is not None
        else parse_lan_whitelist_networks(lan_whitelist)
    )

    # Check literal or obfuscated IPv4/IPv6 up front so permanent metadata hard-blocks
    # always apply even when strict=False and without waiting for DNS resolution.
    try:
        literal_ip: ipaddress.IPv4Address | ipaddress.IPv6Address | None = ipaddress.ip_address(
            host_norm
        )
    except ValueError:
        literal_ip = _parse_obfuscated_ipv4(host_norm)

    if literal_ip is not None and is_hard_blocked_metadata_ip(literal_ip):
        return (
            False,
            f"Blocked: cloud metadata / link-local address {hostname} ({literal_ip}) is permanently disallowed",
        )

    is_wildcard_ip_dns, embedded_ip = _extract_embedded_wildcard_ip(host_norm)
    if is_wildcard_ip_dns and embedded_ip is not None and is_hard_blocked_metadata_ip(embedded_ip):
        return (
            False,
            f"Blocked: wildcard DNS hostname {hostname} embeds permanently disallowed metadata IP {embedded_ip}",
        )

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

        if is_wildcard_ip_dns:
            if embedded_ip is None:
                return False, f"Blocked: unverified wildcard DNS rebinding host {hostname}"
            emb_norm = _normalize_addr(embedded_ip)
            approved_emb = private_allowed and any(emb_norm in net for net in _RFC1918)
            if _is_forbidden_ip(
                embedded_ip,
                allow_private=approved_emb,
                allow_fake_ip_dns=False,
                lan_whitelist=effective_lan_nets,
            ):
                return (
                    False,
                    f"Blocked: wildcard DNS hostname {hostname} embeds disallowed IP {embedded_ip}",
                )

        if literal_ip is not None:
            lit_norm = _normalize_addr(literal_ip)
            approved_lit = private_allowed and any(lit_norm in net for net in _RFC1918)
            if _is_blocked(literal_ip, strict=False) or _is_forbidden_ip(
                literal_ip,
                allow_private=approved_lit,
                allow_fake_ip_dns=effective_allow_fake_ip,
                lan_whitelist=effective_lan_nets,
            ):
                return (
                    False,
                    f"Blocked: literal/obfuscated address {hostname} ({literal_ip}) is disallowed",
                )
            return True, ""

    try:
        infos = socket.getaddrinfo(hostname, None, socket.AF_UNSPEC, socket.SOCK_STREAM)
    except socket.gaierror:
        return False, f"Cannot resolve hostname: {hostname}"

    resolved = False
    for info in infos:
        try:
            addr = ipaddress.ip_address(str(info[4][0]).split("%", 1)[0])
        except ValueError:
            continue
        resolved = True
        normalized = _normalize_addr(addr)
        approved_rfc1918 = private_allowed and any(normalized in network for network in _RFC1918)
        # Under Fake-IP TUN (198.18.0.0/15), allow resolved Fake-IP ONLY when Fake-IP toggle
        # is enabled and NEVER for unverified wildcard DNS rebinding domains.
        is_fake_ip_res = (
            isinstance(normalized, ipaddress.IPv4Address) and normalized in _FAKE_IP_PROXY_NET
        )
        if strict and is_fake_ip_res and (is_wildcard_ip_dns and embedded_ip is None):
            return (
                False,
                f"Blocked: wildcard host {hostname} resolved via Fake-IP without public embedded IP",
            )
        if _is_blocked(addr, strict=False) or (
            _is_blocked(
                addr,
                strict=strict,
                allow_fake_ip=effective_allow_fake_ip and not (is_wildcard_ip_dns and embedded_ip is None),
                lan_networks=effective_lan_nets,
            )
            and not approved_rfc1918
        ):
            return False, (
                f"Blocked: {hostname} resolves to a disallowed address ({addr}). "
                "A server you configure yourself must be reachable on the public internet."
                if strict
                else f"Blocked: {hostname} resolves to link-local/metadata address {addr}"
            )
    return (True, "") if resolved else (False, "No usable address resolved for this MCP host")


async def validate_mcp_url_async(
    url: str,
    *,
    strict: bool = False,
    trusted_origin: str | None = None,
    allow_fake_ip: bool | None = None,
    lan_whitelist: Iterable[str] | None = None,
) -> tuple[bool, str]:
    """:func:`validate_mcp_url` off the event loop.

    The check resolves DNS with a blocking call, which on a slow or dead
    resolver stalls for seconds. On the event loop that is not one slow request
    — it is every request in the process, so any caller already inside async
    code uses this.
    """
    import asyncio

    return await asyncio.to_thread(
        validate_mcp_url,
        url,
        strict=strict,
        trusted_origin=trusted_origin,
        allow_fake_ip=allow_fake_ip,
        lan_whitelist=lan_whitelist,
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
