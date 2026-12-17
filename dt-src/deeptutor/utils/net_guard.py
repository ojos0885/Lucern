"""Unified outbound URL (SSRF) and bounded-decompression security guards."""

from __future__ import annotations

from dataclasses import dataclass
import gzip
import io
import ipaddress
import re
import socket
from typing import BinaryIO, Iterable
from urllib.parse import unquote, urlparse

# Cloud metadata & link-local ranges that are PERMANENTLY hard-blocked regardless
# of any Fake-IP toggle, LAN whitelist, or allow_private flag.
_HARD_BLOCKED_METADATA_NETWORKS: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...] = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),  # AWS/GCP/Azure link-local IMDS (169.254.169.254)
    ipaddress.ip_network("100.100.100.200/32"),  # Alibaba Cloud ECS metadata
    ipaddress.ip_network("fe80::/10"),  # IPv6 link-local
    ipaddress.ip_network("fd00:ec2::254/128"),  # AWS IPv6 IMDS
    ipaddress.ip_network("::/128"),  # IPv6 unspecified
)

_HARD_BLOCKED_METADATA_HOSTNAMES = frozenset(
    {
        "metadata.google.internal",
        "metadata.goog",
        "metadata.azure.internal",
        "instance-data",
        "instance-data.ec2.internal",
        "metadata",
        "metadata.tencentyun.com",
        "169.254.169.254",
        "100.100.100.200",
        "fd00:ec2::254",
    }
)

_BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
        *_HARD_BLOCKED_METADATA_HOSTNAMES,
    }
)

_BLOCKED_SUFFIXES = (
    ".local",
    ".internal",
    ".lan",
    ".localhost",
    ".home.arpa",
    # BUG-42: Always-loopback public wildcard alias domains (bypass DNS checks under Fake-IP TUN proxies)
    ".localtest.me",
    ".lvh.me",
    ".vcap.me",
    ".localho.st",
    # R17-HIGH-03: Known DNS-rebinding services (e.g. V2-Holdout `rbndr.us`)
    ".rbndr.us",
    ".1u.ms",
    ".rebind.network",
)
_LOOPBACK_ALIAS_ROOTS = frozenset(
    {"localtest.me", "lvh.me", "vcap.me", "localho.st", "rbndr.us", "1u.ms", "rebind.network"}
)
# BUG-42: Wildcard IP-in-DNS services whose subdomain encodes the resolved IP address.
_WILDCARD_IP_DNS_SUFFIXES = (
    ".nip.io",
    ".sslip.io",
    ".xip.io",
    ".traefik.me",
    ".nip.dev",
    ".sslip.dev",
)
_DASHED_IPV4_RE = re.compile(r"(?:^|[.-])(\d{1,3})-(\d{1,3})-(\d{1,3})-(\d{1,3})$")
_HEX8_IPV4_RE = re.compile(r"^(?:0x)?([0-9a-f]{8})$", re.I)
# RFC 2544 benchmarking range (198.18.0.0/15) is commonly used by virtual TUN DNS
# resolvers (Fake-IP, e.g. Clash/Mihomo). Blocked by default; opt-in via Network
# settings (`ssrf_allow_proxy_fake_ip`) or explicit caller flag.
_FAKE_IP_PROXY_NET = ipaddress.ip_network("198.18.0.0/15")
_MAX_LAN_WHITELIST_ENTRIES = 64


@dataclass(frozen=True)
class SSRFPolicy:
    """Effective runtime SSRF allowlist policy (cloud metadata is always blocked)."""

    allow_proxy_fake_ip: bool = False
    lan_whitelist: tuple[str, ...] = ()
    lan_networks: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...] = ()


_IPV4_MAPPED_PREFIX = ipaddress.ip_network("::ffff:0:0/96")
_NAT64_WELL_KNOWN_PREFIX = ipaddress.ip_network("64:ff9b::/96")
_IPV4_COMPAT_PREFIX = ipaddress.ip_network("::/96")
_HARD_BLOCKED_TRANSITION_V6_NETWORKS: tuple[ipaddress.IPv6Network, ...] = (
    ipaddress.ip_network("64:ff9b::0.0.0.0/104"),
    ipaddress.ip_network("64:ff9b::169.254.0.0/112"),
    ipaddress.ip_network("64:ff9b::100.100.100.200/128"),
    ipaddress.ip_network("2002:0000::/24"),
    ipaddress.ip_network("2002:a9fe::/32"),
    ipaddress.ip_network("2002:6464:64c8::/48"),
    ipaddress.ip_network("::169.254.0.0/112"),
    ipaddress.ip_network("::100.100.100.200/128"),
)


def unwrap_ip(
    ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """Unwrap IPv4-mapped IPv6 addresses (e.g. ``::ffff:169.254.169.254``) to IPv4."""
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        return ip_obj.ipv4_mapped
    return ip_obj


def _embedded_ipv4_addresses(
    ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> tuple[ipaddress.IPv4Address, ...]:
    """Extract IPv4 addresses embedded inside IPv6 transition formats (NAT64/6to4/Teredo/compat)."""
    if not isinstance(ip_obj, ipaddress.IPv6Address):
        return ()
    found: list[ipaddress.IPv4Address] = []
    if ip_obj.ipv4_mapped is not None:
        found.append(ip_obj.ipv4_mapped)
    if ip_obj.sixtofour is not None:
        found.append(ip_obj.sixtofour)
    if ip_obj.teredo is not None:
        found.extend(ip_obj.teredo)
    if ip_obj in _NAT64_WELL_KNOWN_PREFIX:
        found.append(ipaddress.IPv4Address(int(ip_obj) & 0xFFFFFFFF))
    elif ip_obj in _IPV4_COMPAT_PREFIX and int(ip_obj) > 1:
        found.append(ipaddress.IPv4Address(int(ip_obj) & 0xFFFFFFFF))
    return tuple(found)


def is_hard_blocked_metadata_hostname(host: str) -> bool:
    """Return True if *host* names a cloud metadata endpoint (never bypassable)."""
    norm = (host or "").strip().strip("[]").rstrip(".").lower()
    if not norm:
        return False
    return (
        norm in _HARD_BLOCKED_METADATA_HOSTNAMES
        or norm.endswith(".metadata.google.internal")
        or norm.endswith(".metadata.goog")
        or norm.endswith(".metadata.azure.internal")
    )


def _is_raw_metadata_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if ip_obj.is_link_local or ip_obj.is_unspecified or ip_obj.is_multicast:
        return True
    return any(
        ip_obj.version == net.version and ip_obj in net
        for net in _HARD_BLOCKED_METADATA_NETWORKS
    )


def is_hard_blocked_metadata_ip(
    ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> bool:
    """Return True if *ip_obj* falls in any permanently blocked metadata/link-local range."""
    unwrapped = unwrap_ip(ip_obj)
    if _is_raw_metadata_ip(unwrapped):
        return True
    return any(_is_raw_metadata_ip(emb) for emb in _embedded_ipv4_addresses(ip_obj))


def _split_whitelist_tokens(raw: object) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        items = re.split(r"[,;\s]+", raw)
    elif isinstance(raw, (list, tuple, set)):
        items = []
        for entry in raw:
            if isinstance(entry, str):
                items.extend(re.split(r"[,;\s]+", entry))
    else:
        return []
    return [token.strip() for token in items if token and token.strip()]


def _parse_single_lan_network(
    token: str,
) -> tuple[str, ipaddress.IPv4Network | ipaddress.IPv6Network]:
    cleaned = token.strip()
    if "/" in cleaned:
        try:
            net = ipaddress.ip_network(cleaned, strict=False)
        except ValueError as exc:
            raise ValueError(f"Invalid LAN whitelist CIDR: {cleaned!r}") from exc
        if isinstance(net, ipaddress.IPv6Network) and net.overlaps(_IPV4_MAPPED_PREFIX):
            if net.prefixlen < 96:
                raise ValueError(
                    f"LAN whitelist entry {cleaned!r} spans IPv4-mapped metadata ranges."
                )
            net = ipaddress.IPv4Network(
                (int(net.network_address) & 0xFFFFFFFF, net.prefixlen - 96),
                strict=False,
            )
        canonical = str(net)
    else:
        try:
            raw_addr = ipaddress.ip_address(cleaned.strip("[]"))
        except ValueError as exc:
            raise ValueError(f"Invalid LAN whitelist IP address: {cleaned!r}") from exc
        if is_hard_blocked_metadata_ip(raw_addr):
            raise ValueError(
                f"LAN whitelist entry {cleaned!r} targets a permanently blocked cloud metadata address."
            )
        addr = unwrap_ip(raw_addr)
        net = ipaddress.ip_network(f"{addr}/{addr.max_prefixlen}", strict=False)
        canonical = str(addr)

    if net.prefixlen == 0:
        raise ValueError(f"Overly broad CIDR {cleaned!r} is not allowed in LAN whitelist.")
    for blocked in _HARD_BLOCKED_METADATA_NETWORKS:
        if net.version == blocked.version and net.overlaps(blocked):
            raise ValueError(
                f"LAN whitelist entry {cleaned!r} overlaps permanently blocked cloud metadata range {blocked}."
            )
    if isinstance(net, ipaddress.IPv6Network):
        for transition_blocked in _HARD_BLOCKED_TRANSITION_V6_NETWORKS:
            if net.overlaps(transition_blocked):
                raise ValueError(
                    f"LAN whitelist entry {cleaned!r} overlaps permanently blocked cloud metadata transition range {transition_blocked}."
                )
    return canonical, net


def validate_lan_whitelist(raw: object) -> list[str]:
    """Strictly validate user-supplied LAN IP/CIDR whitelist entries.

    Rejects malformed syntax, wildcard ``/0`` networks, and any IP/CIDR that
    overlaps permanently hard-blocked cloud metadata ranges.
    """
    tokens = _split_whitelist_tokens(raw)
    if len(tokens) > _MAX_LAN_WHITELIST_ENTRIES:
        raise ValueError(
            f"LAN whitelist supports at most {_MAX_LAN_WHITELIST_ENTRIES} entries."
        )
    result: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        canonical, _net = _parse_single_lan_network(token)
        if canonical not in seen:
            seen.add(canonical)
            result.append(canonical)
    return result


def normalize_lan_whitelist(raw: object) -> list[str]:
    """Best-effort normalization used when loading persisted settings."""
    result: list[str] = []
    seen: set[str] = set()
    for token in _split_whitelist_tokens(raw):
        if len(result) >= _MAX_LAN_WHITELIST_ENTRIES:
            break
        try:
            canonical, _net = _parse_single_lan_network(token)
        except ValueError:
            continue
        if canonical not in seen:
            seen.add(canonical)
            result.append(canonical)
    return result


def parse_lan_whitelist_networks(
    entries: Iterable[str] | None,
) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    """Parse validated LAN whitelist IP/CIDR strings into network objects."""
    if not entries:
        return ()
    nets: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for token in _split_whitelist_tokens(list(entries)):
        try:
            _canonical, net = _parse_single_lan_network(token)
        except ValueError:
            continue
        nets.append(net)
    return tuple(nets)


def is_ip_in_lan_whitelist(
    ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address,
    lan_networks: Iterable[ipaddress.IPv4Network | ipaddress.IPv6Network],
) -> bool:
    """Return True if *ip_obj* matches *lan_networks* and is NOT a hard-blocked metadata IP."""
    unwrapped = unwrap_ip(ip_obj)
    if is_hard_blocked_metadata_ip(unwrapped):
        return False
    return any(unwrapped.version == net.version and unwrapped in net for net in lan_networks)


def get_ssrf_policy() -> SSRFPolicy:
    """Load the effective SSRF Fake-IP and LAN whitelist policy from runtime settings."""
    try:
        from deeptutor.services.config.runtime_settings import load_system_settings

        system = load_system_settings(include_process_overrides=True)
    except Exception:
        return SSRFPolicy()
    allow_fake = bool(system.get("ssrf_allow_proxy_fake_ip", False))
    raw_whitelist = normalize_lan_whitelist(system.get("ssrf_lan_whitelist"))
    return SSRFPolicy(
        allow_proxy_fake_ip=allow_fake,
        lan_whitelist=tuple(raw_whitelist),
        lan_networks=parse_lan_whitelist_networks(raw_whitelist),
    )


def _extract_embedded_wildcard_ip(host: str) -> tuple[bool, ipaddress.IPv4Address | ipaddress.IPv6Address | None]:
    """BUG-42: Detect IP-in-DNS wildcard domains (`*.nip.io`, `*.sslip.io`, `*.xip.io`, etc.)
    and parse any IPv4/IPv6 embedded in their subdomain labels (dotted, dashed, hex, decimal)."""
    matched_suffix = next((s for s in _WILDCARD_IP_DNS_SUFFIXES if host.endswith(s)), "")
    if not matched_suffix:
        return False, None
    prefix = host[: -len(matched_suffix)].strip(".")
    if not prefix:
        return True, None
    labels = [lbl for lbl in prefix.split(".") if lbl]
    # 1. Trailing dotted IPv4 (e.g. `foo.127.0.0.1.nip.io` or `127.0.0.1.nip.io`)
    if len(labels) >= 4:
        cand4 = ".".join(labels[-4:])
        try:
            return True, ipaddress.IPv4Address(cand4)
        except ValueError:
            obf4 = _parse_obfuscated_ipv4(cand4)
            if obf4 is not None:
                return True, obf4
    # 2. Check rightmost label (and prefix) for dashed IPv4 (`10-0-0-1`, `app-127-0-0-1`),
    #    hex IPv4 (`7f000001`, `0x7f000001`), decimal IPv4 (`2130706433`), or dashed IPv6 (`--1`, `fe80--1`)
    tail = labels[-1]
    m_dash = _DASHED_IPV4_RE.search(tail)
    if m_dash:
        try:
            return True, ipaddress.IPv4Address(".".join(m_dash.groups()))
        except ValueError:
            pass
    m_hex = _HEX8_IPV4_RE.fullmatch(tail)
    if m_hex:
        try:
            return True, ipaddress.IPv4Address(int(m_hex.group(1), 16))
        except ValueError:
            pass
    obf = _parse_obfuscated_ipv4(tail)
    if obf is not None:
        return True, obf
    if "-" in tail:
        v6_cand = tail.replace("-", ":")
        try:
            return True, ipaddress.IPv6Address(v6_cand)
        except ValueError:
            pass
    return True, None


def _is_forbidden_ip(
    ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address,
    *,
    allow_private: bool = False,
    allow_fake_ip_dns: bool = False,
    lan_whitelist: Iterable[ipaddress.IPv4Network | ipaddress.IPv6Network] | None = None,
) -> bool:
    # Unwrap IPv4-mapped IPv6 addresses (e.g. ::ffff:169.254.169.254) so they cannot bypass IPv4 checks.
    ip_obj = unwrap_ip(ip_obj)
    # Permanent unbypassable cloud metadata & link-local hard-block FIRST.
    if is_hard_blocked_metadata_ip(ip_obj):
        return True
    if (
        allow_fake_ip_dns
        and isinstance(ip_obj, ipaddress.IPv4Address)
        and ip_obj in _FAKE_IP_PROXY_NET
    ):
        return False
    if lan_whitelist and is_ip_in_lan_whitelist(ip_obj, lan_whitelist):
        return False
    if not allow_private:
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_reserved or not ip_obj.is_global:
            return True
    return False


def _parse_obfuscated_ipv4(host: str) -> ipaddress.IPv4Address | None:
    """R8-LOW-03: Parse obfuscated inet_aton IPv4 literals (decimal 2130706433, hex 0x7f000001,
    octal 0177.0.0.1, shorthand 127.1) even when resolve_dns=False."""
    parts = host.split(".")
    if not parts or len(parts) > 4:
        return None
    nums: list[int] = []
    for part in parts:
        if not part:
            return None
        try:
            if part.startswith(("0x", "0X")):
                val = int(part, 16)
            elif len(part) > 1 and part.startswith("0") and all(c in "01234567" for c in part):
                val = int(part, 8)
            elif part.isdigit():
                val = int(part, 10)
            else:
                return None
        except ValueError:
            return None
        if val < 0:
            return None
        nums.append(val)
    try:
        if len(nums) == 1:
            ip_int = nums[0]
        elif len(nums) == 2:
            if nums[0] > 0xFF or nums[1] > 0xFFFFFF:
                return None
            ip_int = (nums[0] << 24) | nums[1]
        elif len(nums) == 3:
            if nums[0] > 0xFF or nums[1] > 0xFF or nums[2] > 0xFFFF:
                return None
            ip_int = (nums[0] << 24) | (nums[1] << 16) | nums[2]
        else:
            if any(v > 0xFF for v in nums):
                return None
            ip_int = (nums[0] << 24) | (nums[1] << 16) | (nums[2] << 8) | nums[3]
        if 0 <= ip_int <= 0xFFFFFFFF:
            return ipaddress.IPv4Address(ip_int)
    except ValueError:
        return None
    return None


_RFC2606_TEST_SUFFIXES = (".example", ".test", ".invalid")


def validate_outbound_url(
    raw_url: str,
    *,
    allowed_schemes: Iterable[str] = ("https",),
    allow_private: bool = False,
    allow_fake_ip: bool | None = None,
    lan_whitelist: Iterable[str] | None = None,
    resolve_dns: bool = True,
    fail_closed_dns: bool = True,
    context: str = "Outbound URL",
) -> str:
    """Validate an outbound HTTP(S) URL against SSRF, including DNS resolution checks.

    Rejects disallowed schemes, internal/metadata hostnames, non-global IP literals,
    and hostnames whose DNS records resolve to loopback/private/link-local/reserved IPs.
    Honors the operator's Fake-IP (``198.18.0.0/15``) toggle and LAN IP/CIDR whitelist,
    while permanently hard-blocking cloud metadata endpoints regardless of any setting.
    When ``fail_closed_dns`` is True (default), DNS resolution failures are rejected
    except for reserved RFC 2606 test domains (``*.example`` / ``*.test``) used by
    offline mock transports.
    """
    clean = str(raw_url or "").strip()
    if not clean:
        raise ValueError(f"{context} is required.")
    parsed = urlparse(clean)
    schemes = {s.lower() for s in allowed_schemes}
    if parsed.scheme.lower() not in schemes or not parsed.hostname:
        scheme_desc = " or ".join(f"{s}://" for s in sorted(schemes))
        raise ValueError(f"{context} must use {scheme_desc} with a valid public hostname.")

    host = parsed.hostname.strip().rstrip(".").lower()
    if not host:
        raise ValueError(f"{context} must include a valid hostname.")
    # R17-HIGH-03: Reject percent-encoded hostnames (e.g. V2-Holdout H2_G15 `%31%32%37%2e%30%2e%30%2e%31`)
    # and embedded URL credentials before any IP/DNS classification!
    if "%" in host or "%" in (parsed.netloc or "").split("@")[-1]:
        decoded_host = unquote(host)
        raise ValueError(
            f"Percent-encoded hostnames ({decoded_host!r}) are not allowed for {context}."
        )
    if parsed.username or parsed.password:
        raise ValueError(f"Embedded credentials in URL are not allowed for {context}.")

    # Cloud metadata hostnames are permanently hard-blocked before any policy lookup.
    if is_hard_blocked_metadata_hostname(host):
        raise ValueError(f"Cloud metadata hostnames are permanently blocked for {context}.")

    policy = get_ssrf_policy() if (allow_fake_ip is None or lan_whitelist is None) else None
    effective_allow_fake_ip = (
        policy.allow_proxy_fake_ip if allow_fake_ip is None and policy is not None else bool(allow_fake_ip)
    )
    effective_lan_nets = (
        policy.lan_networks
        if lan_whitelist is None and policy is not None
        else parse_lan_whitelist_networks(lan_whitelist)
    )

    if (
        host in _BLOCKED_HOSTNAMES
        or host in _LOOPBACK_ALIAS_ROOTS
        or any(host.endswith(suffix) for suffix in _BLOCKED_SUFFIXES)
    ):
        raise ValueError(f"Local or internal hostnames are not allowed for {context}.")

    # BUG-42: Statically reject IP-in-DNS wildcard rebinding domains encoding private/loopback IPs
    # BEFORE DNS resolution (essential when RFC 2544 virtual TUN DNS maps hostnames to 198.18.0.0/15).
    is_wildcard_ip_dns, embedded_ip = _extract_embedded_wildcard_ip(host)
    if is_wildcard_ip_dns:
        if embedded_ip is not None and _is_forbidden_ip(
            embedded_ip,
            allow_private=allow_private,
            allow_fake_ip_dns=False,
            lan_whitelist=effective_lan_nets,
        ):
            raise ValueError(
                f"Wildcard DNS rebinding hostname embedding a private/loopback IP is not allowed for {context}."
            )

    # Check literal IP first (handles IPv4, IPv6, IPv4-mapped IPv6, and obfuscated
    # decimal/octal/hex IPv4 literals even when resolve_dns=False).
    try:
        literal_ip = ipaddress.ip_address(host)
    except ValueError:
        literal_ip = _parse_obfuscated_ipv4(host)

    if literal_ip is not None:
        if _is_forbidden_ip(
            literal_ip,
            allow_private=allow_private,
            allow_fake_ip_dns=effective_allow_fake_ip,
            lan_whitelist=effective_lan_nets,
        ):
            raise ValueError(f"Private, loopback, or link-local IP addresses are not allowed for {context}.")
        return clean

    # Resolve DNS to prevent DNS-rebinding / split-horizon internal IP SSRF.
    if resolve_dns:
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
        is_rfc2606_test = host in {"example.com", "example.org", "example.net"} or any(
            host.endswith(sfx) for sfx in _RFC2606_TEST_SUFFIXES
        )
        try:
            addrinfos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            if fail_closed_dns and not is_rfc2606_test:
                raise ValueError(
                    f"Could not resolve hostname for {context}; refusing unverified outbound request."
                ) from exc
            addrinfos = []
        for _family, _socktype, _proto, _canonname, sockaddr in addrinfos:
            ip_str = str(sockaddr[0]).split("%", 1)[0]
            try:
                resolved_ip = ipaddress.ip_address(ip_str)
            except ValueError:
                continue
            # For wildcard IP-in-DNS services whose embedded IP could not be verified as public,
            # do NOT allow Fake-IP DNS (198.18.0.0/15) to bypass SSRF checks.
            allow_fake = effective_allow_fake_ip and not (is_wildcard_ip_dns and embedded_ip is None)
            if _is_forbidden_ip(
                resolved_ip,
                allow_private=allow_private,
                allow_fake_ip_dns=allow_fake,
                lan_whitelist=effective_lan_nets,
            ):
                raise ValueError(
                    f"Resolved address for {context} is in a blocked private/internal IP range."
                )

    return clean


def decompress_gzip_bounded(gz_bytes: bytes, *, max_bytes: int) -> bytes:
    """Stream-decompress gzip bytes with a hard ceiling to defeat decompression bombs."""
    out = bytearray()
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(gz_bytes), mode="rb") as gz:
            while True:
                chunk = gz.read(65536)
                if not chunk:
                    break
                if len(out) + len(chunk) > max_bytes:
                    raise ValueError(f"Decompressed payload exceeds safety cap ({max_bytes} bytes).")
                out.extend(chunk)
    except ValueError:
        raise
    except OSError as exc:
        raise ValueError("Payload is not valid gzip data.") from exc
    return bytes(out)


def read_stream_bounded(stream: BinaryIO, *, max_bytes: int) -> bytes:
    """Read a binary stream in bounded chunks, raising ValueError if ``max_bytes`` is exceeded."""
    out = bytearray()
    while True:
        chunk = stream.read(65536)
        if not chunk:
            break
        if len(out) + len(chunk) > max_bytes:
            raise ValueError(f"Stream exceeds safety cap ({max_bytes} bytes).")
        out.extend(chunk)
    return bytes(out)
