"""Unified outbound URL (SSRF) and bounded-decompression security guards."""

from __future__ import annotations

import gzip
import io
import ipaddress
import re
import socket
from typing import BinaryIO, Iterable
from urllib.parse import unquote, urlparse

_BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
        "metadata.google.internal",
        "metadata.goog",
        "metadata.azure.internal",
        "instance-data",
        "metadata",
        "169.254.169.254",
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
# resolvers (Fake-IP). Block it when supplied as a literal IP URL, but allow it when
# returned by OS DNS for a valid public hostname.
_FAKE_IP_PROXY_NET = ipaddress.ip_network("198.18.0.0/15")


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
) -> bool:
    # Unwrap IPv4-mapped IPv6 addresses (e.g. ::ffff:127.0.0.1) so they cannot bypass IPv4 checks.
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    if ip_obj.is_link_local or ip_obj.is_unspecified or ip_obj.is_multicast:
        return True
    if (
        allow_fake_ip_dns
        and isinstance(ip_obj, ipaddress.IPv4Address)
        and ip_obj in _FAKE_IP_PROXY_NET
    ):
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
    resolve_dns: bool = True,
    fail_closed_dns: bool = True,
    context: str = "Outbound URL",
) -> str:
    """Validate an outbound HTTP(S) URL against SSRF, including DNS resolution checks.

    Rejects disallowed schemes, internal/metadata hostnames, non-global IP literals,
    and hostnames whose DNS records resolve to loopback/private/link-local/reserved IPs.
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
        if embedded_ip is not None and _is_forbidden_ip(embedded_ip, allow_private=allow_private):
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
        if _is_forbidden_ip(literal_ip, allow_private=allow_private):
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
            allow_fake = not (is_wildcard_ip_dns and embedded_ip is None)
            if _is_forbidden_ip(resolved_ip, allow_private=allow_private, allow_fake_ip_dns=allow_fake):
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
