"""Local perimeter guard against CORS wildcards, CSWSH, DNS rebinding, and LAN takeover.

Defends both HTTP and WebSocket scopes at the ASGI perimeter (and as a reusable
helper inside ``ws_require_auth``):

1. **Bind host safety**: Defaults bare-metal installs to ``127.0.0.1`` while
   preserving ``0.0.0.0`` automatically inside containers or when explicitly
   requested via ``--host`` / ``--lan`` / ``DEEPTUTOR_HOST``.
2. **Explicit CORS allowlist**: Replaces permissive ``https?://.*`` regex with
   loopback (``localhost``, ``127.0.0.1``, ``[::1]``) + explicit configured
   origins only.
3. **Anti-DNS-Rebinding (CVE-2025-49596 class)**: Validates the incoming
   ``Host`` header (and trusted proxy ``x-deeptutor-frontend-host``) against
   loopback, private IP literals (immune to DNS rebinding), and explicitly
   configured hosts.
4. **Anti-CSWSH & Anti-Cross-Origin Mutation**: Enforces Origin +
   ``Sec-Fetch-Site`` validation on WebSocket handshakes and HTTP API requests,
   and blocks form-based simple-request CSRF on host-execution/credential routes.
5. **Non-Loopback LAN Companion Gate**: On bare-metal single-user instances
   (``AUTH_ENABLED=false``), non-loopback LAN callers must present a paired
   ``dt_lan_...`` companion token, and paired companions can never access
   host-execution or security-administration routes.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from typing import Any, Sequence
from urllib.parse import parse_qs, urlsplit

from deeptutor.core.request_context import get_lan_companion_device as get_lan_companion_device
from deeptutor.core.request_context import lan_companion_device as _LAN_COMPANION_DEVICE
from deeptutor.runtime.network import (
    extract_hostname,
    is_loopback_hostname,
    is_private_ip_literal,
    is_running_in_container,
)
from deeptutor.services.config import load_auth_settings, load_system_settings
from deeptutor.services.config.origins import normalize_origins

DEVICE_TOKEN_PREFIX = "dt_lan_"


def verify_lan_token(raw_token: str) -> Any:
    from deeptutor.services.lan_pairing import verify_lan_token as _verify_lan_token

    return _verify_lan_token(raw_token)

logger = logging.getLogger(__name__)

FRONTEND_HOST_HEADER = "x-deeptutor-frontend-host"

_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# Global model/probe settings, memory, capabilities, and host-side KB connectors.
# These routes accept JSON and do not receive form uploads.
_ADMIN_JSON_PATHS = (
    "/api/settings/vault",
    "/api/settings/diagnostics/bundle",
    "/api/settings/beta-telemetry",
    "/api/settings/tests",
    "/api/settings/services",
    "/api/settings/provider-funds",
    "/api/settings/billing",
    "/api/settings/video-learning",
    "/api/system/test",
    "/api/memory/settings",
    "/api/capabilities/settings",
    "/api/knowledge-bases/connect-folder",
    "/api/knowledge-bases/connect-obsidian",
    "/api/knowledge-bases/probe-folder",
)
_KB_FOLDER_LINK = re.compile(r"/api/knowledge-bases/[^/]+/link-folder/?\Z")

# Routes that can trigger host command execution, redirect API credentials,
# alter security posture, access host filesystems, or manage LAN pairing trust.
HIGH_RISK_MUTATION_PREFIXES: tuple[str, ...] = (
    *_ADMIN_JSON_PATHS,
    "/api/settings/mcp",
    "/api/settings/models",
    "/api/settings/system",
    "/api/settings/network",
    "/api/settings/apply",
    "/api/settings/workspace",
    "/api/settings/backup",
    "/api/settings/catalog",
    "/api/settings/test-provider",
    "/api/settings/fetch-models",
    "/api/settings/document-parsing",
    "/api/settings/mineru",
    "/api/settings/reset",
    "/api/settings/enabled-tools",
    "/api/skills",
    "/api/space/cli-apps",
    "/api/space/mcp",
    "/api/knowledge-bases/rag-pipelines",
    "/api/lan-pairing/sessions",
    "/api/lan-pairing/devices",
    "/api/setup-shortcode",
    "/api/settings/oauth",
    "/api/clipper/tokens",
    "/api/system/update",
    "/api/video-learning/settings",
    "/api/question-notebook/practice/ecosystem",
    "/api/question-notebook/practice/sync/webdav",
    "/api/question-notebook/practice/export/anki-connect",
    "/api/question-notebook/practice/reminders",
    "/api/question-notebook/practice/curated-packs",
    "/api/question-notebook/practice/pocket",
    "/api/reading/browser-repair",
    "/api/reading/browser-diagnostics",
    "/api/auth/family-profiles",
)

# Strict default-deny allowlist for paired LAN companion tokens (dt_lan_...).
# Companions may only reach learner study, reading, sync, chat, and clip-ingest
# routes — never host administration, backup export/import, filesystem ecosystem
# bridges (Obsidian/Zotero), provider/catalog settings, or pairing management.
LAN_COMPANION_ALLOWED_PREFIXES: tuple[str, ...] = (
    "/health/live",
    "/ws",
    "/api/sync",
    "/api/reading",
    "/api/chat",
    "/api/sessions",
    "/api/v1/ws",
    "/api/question",
    "/api/question-notebook",
    "/api/quiz-judge",
    "/api/mastery-paths",
    "/api/learning-journal",
    "/api/study-duration",
    "/api/focus-ledger",
    "/api/notebooks",
    "/api/co-writer",
    "/api/clipper/ingest",
    "/api/dashboard/learning-index",
    "/api/dashboard/learning-library",
    "/api/file-preview",
    "/files/attachments",
    "/files/outputs",
    "/api/voice",
)

# Host-admin / filesystem / credential subpaths carved out of otherwise allowed
# companion prefixes so paired devices stay strictly least-privilege.
_LAN_COMPANION_DENIED_SUBPATHS: tuple[str, ...] = (
    "/api/question-notebook/practice/ecosystem",
    "/api/question-notebook/practice/sync/webdav",
    "/api/question-notebook/practice/export/anki-connect",
    "/api/question-notebook/practice/reminders",
    "/api/question-notebook/practice/curated-packs",
    "/api/question-notebook/practice/pocket",
    "/api/reading/browser-repair",
    "/api/reading/browser-diagnostics",
    "/api/auth/family-profiles",
)

# Safe read-only settings/UI bootstrap routes a paired companion browser needs.
_LAN_COMPANION_READONLY_EXACT: frozenset[str] = frozenset(
    {
        "/api/auth/status",
        "/api/settings/display",
        "/api/settings/ui",
        "/api/settings/llm-options",
    }
)

# Paths permitted from unauthenticated non-loopback LAN peers because they are
# either public liveness probes or enforce their own device-credential auth.
_LAN_PUBLIC_OR_SELF_AUTH_PREFIXES: tuple[str, ...] = (
    "/health/live",
    "/api/lan-pairing/claim",
    "/api/clipper/ingest",
)

_CLIPPER_INGEST_PATH = "/api/clipper/ingest"
_CLIPPER_EXTENSION_ORIGIN_RE = re.compile(
    r"^(?:chrome-extension://[a-p]{32}|moz-extension://[0-9a-f-]{36})$"
)


def is_allowed_clipper_extension_origin(raw_origin: str) -> bool:
    """RT-03: Strictly allow ONLY verified Chrome/Edge/Firefox extension origins on `/api/clipper/ingest`."""
    return bool(_CLIPPER_EXTENSION_ORIGIN_RE.fullmatch(str(raw_origin or "").strip()))

_SIMPLE_CSRF_CONTENT_TYPES: tuple[str, ...] = (
    "application/x-www-form-urlencoded",
    "text/plain",
)

# Strictly JSON-only privileged routes that never accept HTML form or multipart uploads.
_STRICT_JSON_ONLY_PREFIXES: tuple[str, ...] = (
    *_ADMIN_JSON_PATHS,
    "/api/settings/mcp",
    "/api/settings/models",
    "/api/settings/system",
    "/api/settings/network",
    "/api/settings/apply",
    "/api/settings/workspace",
    "/api/space/mcp",
    "/api/space/cli-apps",
    "/api/knowledge-bases/rag-pipelines",
    "/api/lan-pairing/sessions",
    "/api/lan-pairing/devices",
    "/api/setup-shortcode",
    "/api/settings/oauth",
    "/api/clipper/tokens",
    "/api/auth/family-profiles",
)


def _normalize_origin_string(raw: str) -> str:
    text = str(raw or "").strip()
    if not text or text.lower() == "null":
        return ""
    try:
        parsed = urlsplit(text)
    except ValueError:
        return ""
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"} or not parsed.netloc:
        return ""
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        return ""
    hostname = extract_hostname(parsed.netloc)
    if not hostname:
        return ""
    try:
        port = parsed.port
    except ValueError:
        return ""
    formatted_host = f"[{hostname}]" if ":" in hostname else hostname
    default_port = 80 if scheme == "http" else 443
    if port is None or port == default_port:
        return f"{scheme}://{formatted_host}"
    return f"{scheme}://{formatted_host}:{port}"


def _host_from_origin(origin: str) -> str:
    try:
        parsed = urlsplit(origin)
        return (parsed.hostname or "").strip().lower().rstrip(".")
    except ValueError:
        return ""


def _origin_from_url(raw_url: str) -> str:
    text = str(raw_url or "").strip()
    if not text:
        return ""
    try:
        parsed = urlsplit(text)
    except ValueError:
        return ""
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return ""
    return _normalize_origin_string(f"{parsed.scheme}://{parsed.netloc}")


def build_allowed_origins() -> list[str]:
    """Build the strict explicit Origin allowlist for HTTP CORS and WebSockets."""
    system_settings = load_system_settings()
    frontend_port = str(system_settings.get("frontend_port") or "3782")
    backend_port = str(system_settings.get("backend_port") or "8001")
    extra_origins = normalize_origins(
        [system_settings.get("cors_origin"), system_settings.get("cors_origins")]
    )

    candidates: list[str] = [
        f"http://localhost:{frontend_port}",
        f"http://127.0.0.1:{frontend_port}",
        f"http://[::1]:{frontend_port}",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://[::1]:3000",
        f"http://localhost:{backend_port}",
        f"http://127.0.0.1:{backend_port}",
        f"http://[::1]:{backend_port}",
    ]

    desktop_origin = os.environ.get("DEEPTUTOR_DESKTOP_FRONTEND_ORIGIN", "").strip()
    if desktop_origin:
        candidates.append(desktop_origin)

    for key in ("next_public_api_base", "next_public_api_base_external"):
        derived = _origin_from_url(str(system_settings.get(key) or ""))
        if derived:
            candidates.append(derived)

    candidates.extend(extra_origins)

    result: list[str] = []
    seen: set[str] = set()
    for item in candidates:
        normalized = _normalize_origin_string(item)
        if normalized and normalized not in seen:
            seen.add(normalized)
            result.append(normalized)
    return result


def build_allowed_hosts(
    allowed_origins: Sequence[str],
    auth_settings: dict[str, Any] | None = None,
) -> set[str]:
    """Extract explicitly trusted hostnames from configured origins and env."""
    hosts: set[str] = {"localhost", "127.0.0.1", "::1"}
    for origin in allowed_origins:
        host = _host_from_origin(origin)
        if host:
            hosts.add(host)
    for env_name in ("DEEPTUTOR_ALLOWED_HOSTS", "PUBLIC_HOST"):
        raw = os.environ.get(env_name, "")
        for part in raw.replace(";", ",").split(","):
            host = extract_hostname(part)
            if host:
                hosts.add(host)
    if auth_settings:
        for host in auth_settings.get("private_login_hosts") or ():
            clean = extract_hostname(str(host))
            if clean:
                hosts.add(clean)
    return hosts


def is_allowed_host_value(
    raw_host: str,
    *,
    client_host: str,
    allowed_hosts: set[str],
    auth_enabled: bool,
) -> bool:
    """Validate an incoming Host or trusted proxy frontend-host value."""
    hostname = extract_hostname(raw_host)
    if not hostname:
        return False
    if hostname == "testserver" and client_host == "testclient":
        return True
    if is_loopback_hostname(hostname):
        return True
    if is_private_ip_literal(hostname):
        return True
    if hostname in allowed_hosts:
        return True
    # Authenticated multi-user deployments may sit behind a reverse proxy on a
    # custom public domain without explicit DEEPTUTOR_ALLOWED_HOSTS.
    if auth_enabled and not os.environ.get("DEEPTUTOR_ALLOWED_HOSTS", "").strip():
        return True
    return False


def is_allowed_origin_value(
    raw_origin: str,
    *,
    allowed_origins: Sequence[str],
    request_host: str = "",
    trusted_frontend_host: str = "",
) -> bool:
    """Return True if an Origin header matches our strict local/explicit policy."""
    normalized = _normalize_origin_string(raw_origin)
    if not normalized:
        return False
    if normalized in allowed_origins:
        return True

    # Same-origin direct request (e.g. http://127.0.0.1:8001 or http://192.168.x.x:8001)
    # where request_host has already passed Host validation.
    for candidate_host in (request_host, trusted_frontend_host):
        clean_host = str(candidate_host or "").strip()
        if not clean_host:
            continue
        for scheme in ("http", "https"):
            if _normalize_origin_string(f"{scheme}://{clean_host}") == normalized:
                return True
    return False


def is_high_risk_path(path: str) -> bool:
    return bool(_KB_FOLDER_LINK.fullmatch(path)) or any(
        path == prefix or path.startswith(prefix + "/") for prefix in HIGH_RISK_MUTATION_PREFIXES
    )


def is_lan_companion_allowed_path(path: str, method: str = "GET") -> bool:
    """Strict default-deny allowlist for paired ``dt_lan_...`` companion devices."""
    normalized = "/" + str(path or "").lstrip("/")
    if is_high_risk_path(normalized) or normalized.startswith("/api/lan-pairing"):
        return False
    if any(
        normalized == denied or normalized.startswith(denied + "/")
        for denied in _LAN_COMPANION_DENIED_SUBPATHS
    ):
        return False
    # Never let a paired companion mutate partner channel/bot credentials.
    if normalized.startswith("/api/partners/") and any(
        seg in normalized
        for seg in ("/channel-onboarding", "/channels", "/credentials", "/bot-token")
    ):
        return False
    upper_method = str(method or "GET").upper()
    if upper_method in {"GET", "HEAD", "OPTIONS"} and normalized in _LAN_COMPANION_READONLY_EXACT:
        return True
    if upper_method in {"GET", "HEAD", "OPTIONS"} and (
        normalized == "/api/knowledge-bases"
        or (
            normalized.startswith("/api/knowledge-bases/")
            and not normalized.startswith("/api/knowledge-bases/rag-pipelines")
        )
    ):
        return True
    return any(
        normalized == prefix or normalized.startswith(prefix + "/")
        for prefix in LAN_COMPANION_ALLOWED_PREFIXES
    )


def is_lan_family_proxy_allowed_path(path: str, method: str = "GET") -> bool:
    """Strict default-deny allowlist for paired ``dt_lan_...`` family_proxy devices."""
    normalized = "/" + str(path or "").lstrip("/")
    upper_method = str(method or "GET").upper()
    if upper_method == "POST" and normalized == "/api/family-proxy/v1/chat/completions":
        return True
    if upper_method in {"GET", "HEAD"} and normalized in {
        "/api/family-proxy/v1/models",
        "/api/family-proxy/v1/quota",
    }:
        return True
    return False


def _is_lan_exempt_path(path: str) -> bool:
    return any(
        path == prefix or path.startswith(prefix + "/")
        for prefix in _LAN_PUBLIC_OR_SELF_AUTH_PREFIXES
    )


def _is_strict_json_only_path(path: str) -> bool:
    return bool(_KB_FOLDER_LINK.fullmatch(path)) or any(
        path == prefix or path.startswith(prefix + "/") for prefix in _STRICT_JSON_ONLY_PREFIXES
    )


def _extract_lan_token(
    headers: dict[bytes, bytes],
    query_bytes: bytes,
    *,
    allow_query_param: bool = False,
) -> str:
    """Extract a ``dt_lan_...`` companion token.

    Per OWASP API/WebSocket guidance, query-string tokens are never accepted on
    HTTP requests (preventing leakage into logs, browser history, and Referer
    headers); only WebSocket handshakes may fall back to ``lan_token`` when a
    browser cannot attach custom Authorization headers.
    """
    auth_raw = headers.get(b"authorization", b"").decode("latin-1", errors="ignore").strip()
    if auth_raw.lower().startswith("bearer "):
        candidate = auth_raw[7:].strip()
        if candidate.startswith(DEVICE_TOKEN_PREFIX):
            return candidate
    cookie_raw = headers.get(b"cookie", b"").decode("latin-1", errors="ignore")
    if "dt_lan_token=" in cookie_raw:
        for chunk in cookie_raw.split(";"):
            k, _, v = chunk.strip().partition("=")
            if k == "dt_lan_token" and v.startswith(DEVICE_TOKEN_PREFIX):
                return v
    if allow_query_param and query_bytes:
        try:
            params = parse_qs(query_bytes.decode("latin-1", errors="ignore"), keep_blank_values=False)
            for key in ("lan_token", "token"):
                vals = params.get(key)
                if vals and vals[0].startswith(DEVICE_TOKEN_PREFIX):
                    return vals[0]
        except Exception:
            pass
    return ""


def _evaluate_scope(scope: dict[str, Any]) -> tuple[int, str] | None:
    """Evaluate perimeter rules for an HTTP or WebSocket ASGI scope.

    Returns ``None`` when permitted, or ``(http_status_code, detail_message)``.
    """
    scope_type = scope.get("type")
    if scope_type not in {"http", "websocket"}:
        return None

    headers: dict[bytes, bytes] = {
        k.lower(): v for k, v in (scope.get("headers") or ())
    }
    path = str(scope.get("path") or "/")
    method = str(scope.get("method") or "GET").upper() if scope_type == "http" else "GET"

    client = scope.get("client")
    client_host = str(client[0]) if client and len(client) >= 1 and client[0] else ""
    is_testclient = client_host == "testclient"
    is_direct_loopback = is_testclient or is_loopback_hostname(client_host)

    auth_settings = load_auth_settings()
    auth_enabled = bool(auth_settings.get("enabled", False))
    allowed_origins = build_allowed_origins()
    allowed_hosts = build_allowed_hosts(allowed_origins, auth_settings)

    # Validate Host FIRST — including on OPTIONS preflight — to block DNS rebinding.
    raw_host = headers.get(b"host", b"").decode("latin-1", errors="ignore").strip()
    if raw_host and not is_allowed_host_value(
        raw_host,
        client_host=client_host,
        allowed_hosts=allowed_hosts,
        auth_enabled=auth_enabled,
    ):
        logger.warning(
            "Blocked request with disallowed Host header: host=%r path=%s peer=%s",
            raw_host,
            path,
            client_host,
        )
        return (403, "Disallowed Host header")

    # After Host validation, let CORSMiddleware handle OPTIONS preflight cleanly.
    if scope_type == "http" and method == "OPTIONS":
        return None

    # Inspect Next.js forwarded frontend host only when peer is loopback proxy.
    raw_frontend_host = ""
    if is_direct_loopback:
        raw_frontend_host = headers.get(FRONTEND_HOST_HEADER.encode("ascii"), b"").decode(
            "latin-1", errors="ignore"
        ).strip()
        if raw_frontend_host and not is_allowed_host_value(
            raw_frontend_host,
            client_host=client_host,
            allowed_hosts=allowed_hosts,
            auth_enabled=auth_enabled,
        ):
            logger.warning(
                "Blocked request with disallowed forwarded frontend host: host=%r path=%s",
                raw_frontend_host,
                path,
            )
            return (403, "Disallowed frontend Host header")

    frontend_hostname = extract_hostname(raw_frontend_host) if raw_frontend_host else ""
    effective_loopback = is_direct_loopback and (
        not frontend_hostname or is_loopback_hostname(frontend_hostname)
    )

    # Validate Origin + Sec-Fetch-Site against cross-origin browser attacks & CSWSH.
    raw_origin = headers.get(b"origin", b"").decode("latin-1", errors="ignore").strip()
    sec_fetch_site = headers.get(b"sec-fetch-site", b"").decode("latin-1", errors="ignore").strip().lower()

    origin_ok = True
    if raw_origin:
        # RT-03: Single-route MV3 extension origin allowance strictly scoped to /api/clipper/ingest.
        if (
            scope_type == "http"
            and path == _CLIPPER_INGEST_PATH
            and is_allowed_clipper_extension_origin(raw_origin)
        ):
            origin_ok = True
        else:
            origin_ok = is_allowed_origin_value(
                raw_origin,
                allowed_origins=allowed_origins,
                request_host=raw_host,
                trusted_frontend_host=raw_frontend_host,
            )
        if not origin_ok:
            if scope_type == "websocket":
                logger.warning(
                    "Blocked cross-origin WebSocket handshake: origin=%r path=%s",
                    raw_origin,
                    path,
                )
                return (403, "Disallowed WebSocket Origin")
            # Block cross-origin browser mutations even when AUTH_ENABLED=true
            # (protects SameSite=None auth cookies against CSRF per OWASP Fetch Metadata).
            if method in _MUTATING_METHODS:
                logger.warning(
                    "Blocked cross-origin mutating request: origin=%r method=%s path=%s",
                    raw_origin,
                    method,
                    path,
                )
                return (403, "Disallowed cross-origin request")
            if not auth_enabled and not path.startswith("/health"):
                logger.warning(
                    "Blocked cross-origin local API request: origin=%r method=%s path=%s",
                    raw_origin,
                    method,
                    path,
                )
                return (403, "Disallowed cross-origin request")

    # Reject browser Fetch Metadata cross-site state changes when no allowed Origin exists.
    if (
        scope_type == "http"
        and method in _MUTATING_METHODS
        and sec_fetch_site == "cross-site"
        and not (raw_origin and origin_ok)
    ):
        logger.warning(
            "Blocked cross-site mutating request: sec_fetch_site=%r method=%s path=%s",
            sec_fetch_site,
            method,
            path,
        )
        return (403, "Cross-site mutation blocked")

    # Block simple-request form/multipart CSRF on high-risk host-exec / credential endpoints.
    if (
        scope_type == "http"
        and not auth_enabled
        and method in _MUTATING_METHODS
        and (is_high_risk_path(path) or (method == "PATCH" and path == "/api/settings"))
    ):
        content_type = headers.get(b"content-type", b"").decode("latin-1", errors="ignore").strip().lower()
        blocked_types = (
            (*_SIMPLE_CSRF_CONTENT_TYPES, "multipart/form-data")
            if _is_strict_json_only_path(path) or (method == "PATCH" and path == "/api/settings")
            else _SIMPLE_CSRF_CONTENT_TYPES
        )
        if any(content_type.startswith(blocked) for blocked in blocked_types):
            logger.warning(
                "Blocked simple-request content type on high-risk endpoint: ct=%r path=%s",
                content_type,
                path,
            )
            return (415, "JSON Content-Type is required for privileged endpoints")

    # Enforce paired LAN companion token gate on bare-metal non-loopback peers
    # AND enforce least-privilege whenever a dt_lan_ token is presented.
    # Always allow /api/lan-pairing/claim through even if a browser holds a stale
    # or revoked dt_lan_token cookie so companions can re-pair cleanly.
    if path == "/api/lan-pairing/claim":
        return None

    lan_token = _extract_lan_token(
        headers,
        scope.get("query_string") or b"",
        allow_query_param=(scope_type == "websocket"),
    )
    if lan_token:
        device = verify_lan_token(lan_token)
        if device is None:
            return (401, "Invalid or revoked LAN companion token")
        device_scope = str(getattr(device, "scope", "companion") or "companion")
        if device_scope == "family_proxy":
            if scope_type != "http" or not is_lan_family_proxy_allowed_path(path, method):
                return (403, "Family proxy tokens may only access family-proxy endpoints")
        elif not is_lan_companion_allowed_path(path, method):
            return (403, "Paired LAN companion devices cannot access host administration endpoints")
        import dataclasses

        device_payload = (
            dataclasses.asdict(device)
            if dataclasses.is_dataclass(device) and not isinstance(device, type)
            else (dict(device) if isinstance(device, dict) else {"device_id": str(getattr(device, "device_id", ""))})
        )
        scope.setdefault("state", {})["lan_companion_device"] = device_payload
        return None

    allow_unauth_lan = os.environ.get("DEEPTUTOR_ALLOW_UNAUTHENTICATED_LAN", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    if (
        not auth_enabled
        and not effective_loopback
        and not allow_unauth_lan
        and not _is_lan_exempt_path(path)
    ):
        logger.warning(
            "Blocked unauthenticated non-loopback request: peer=%s frontend_host=%r container=%s path=%s",
            client_host,
            raw_frontend_host,
            is_running_in_container(),
            path,
        )
        return (401, "LAN access requires a paired device token or enabling authentication")

    return None


def validate_websocket_handshake(ws: Any) -> tuple[bool, str]:
    """Defense-in-depth WebSocket Host/Origin/LAN guard callable from ``ws_require_auth``."""
    verdict = _evaluate_scope(ws.scope)
    if verdict is None:
        return True, ""
    return False, verdict[1]


class LocalOriginHostGuardMiddleware:
    """Pure ASGI perimeter middleware protecting both HTTP and WebSocket scopes."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        # This includes live private settings reads, file locks and device
        # checks. Keep the event loop responsive during desktop startup. Do
        # not cache permissions or dispatch the request before the verdict.
        verdict = (
            await asyncio.to_thread(_evaluate_scope, scope)
            if scope.get("type") in {"http", "websocket"}
            else None
        )
        if verdict is None:
            import dataclasses

            companion = (scope.get("state") or {}).get("lan_companion_device")
            if dataclasses.is_dataclass(companion) and not isinstance(companion, type):
                companion = dataclasses.asdict(companion)
            ctx_token = _LAN_COMPANION_DEVICE.set(companion if isinstance(companion, dict) else None)
            try:
                await self.app(scope, receive, send)
            finally:
                _LAN_COMPANION_DEVICE.reset(ctx_token)
            return

        status_code, detail = verdict
        if scope.get("type") == "websocket":
            ws_code = 4001 if status_code == 401 else 4003
            await send({"type": "websocket.close", "code": ws_code, "reason": detail[:120]})
            return

        body = json.dumps({"detail": detail}).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": status_code,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                    (b"cache-control", b"no-store"),
                    (b"x-content-type-options", b"nosniff"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


class ClipperSingleRoutePnaMiddleware:
    """RT-03: Outermost single-route Chrome/Edge MV3 PNA preflight guard strictly for `/api/clipper/ingest`.

    Intercepts ONLY `OPTIONS /api/clipper/ingest` so extension origins (`chrome-extension://...`,
    `moz-extension://...`) receive `Access-Control-Allow-Private-Network: true` ONLY on
    `/api/clipper/ingest` while global CORS and all other routes remain 100% locked down.
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    @staticmethod
    async def handle_clipper_preflight(scope: dict[str, Any], send: Any) -> bool:
        if not (
            scope.get("type") == "http"
            and str(scope.get("path") or "") == _CLIPPER_INGEST_PATH
            and str(scope.get("method") or "").upper() == "OPTIONS"
        ):
            return False

        headers = {k.lower(): v for k, v in (scope.get("headers") or ())}
        raw_host = headers.get(b"host", b"").decode("latin-1", errors="ignore").strip()
        client = scope.get("client")
        client_host = str(client[0]) if client and len(client) >= 1 and client[0] else ""
        auth_settings = load_auth_settings()
        allowed_hosts = build_allowed_hosts(build_allowed_origins(), auth_settings)
        if raw_host and not is_allowed_host_value(
            raw_host,
            client_host=client_host,
            allowed_hosts=allowed_hosts,
            auth_enabled=bool(auth_settings.get("enabled", False)),
        ):
            body = json.dumps({"detail": "Disallowed Host header"}).encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": 403,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("ascii")),
                        (b"x-content-type-options", b"nosniff"),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return True

        raw_origin = headers.get(b"origin", b"").decode("latin-1", errors="ignore").strip()
        if not is_allowed_clipper_extension_origin(raw_origin):
            body = json.dumps(
                {"detail": "Clipper preflight is restricted to verified browser extension origins."}
            ).encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": 403,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("ascii")),
                        (b"cache-control", b"no-store"),
                        (b"x-content-type-options", b"nosniff"),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return True

        resp_headers: list[tuple[bytes, bytes]] = [
            (b"access-control-allow-origin", raw_origin.encode("ascii")),
            (b"access-control-allow-methods", b"POST, OPTIONS"),
            (b"access-control-allow-headers", b"Authorization, Content-Type"),
            (b"access-control-max-age", b"600"),
            (b"vary", b"Origin"),
            (b"cache-control", b"no-store"),
        ]
        if (
            headers.get(b"access-control-request-private-network", b"")
            .decode("latin-1", errors="ignore")
            .strip()
            .lower()
            == "true"
        ):
            resp_headers.append((b"access-control-allow-private-network", b"true"))
        await send({"type": "http.response.start", "status": 204, "headers": resp_headers})
        await send({"type": "http.response.body", "body": b""})
        return True

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if await self.handle_clipper_preflight(scope, send):
            return
        await self.app(scope, receive, send)


def build_clipper_aware_cors_middleware():
    """Return a Starlette CORSMiddleware subclass keeping `CORSMiddleware` outermost while serving RT-03 single-route PNA."""
    from fastapi.middleware.cors import CORSMiddleware as _StarletteCORSMiddleware

    class CORSMiddleware(_StarletteCORSMiddleware):
        async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
            if await ClipperSingleRoutePnaMiddleware.handle_clipper_preflight(scope, send):
                return
            await super().__call__(scope, receive, send)

    return CORSMiddleware
