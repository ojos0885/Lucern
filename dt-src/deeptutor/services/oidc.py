"""Lazy optional OIDC authentication service (PKCE S256 + JWKS + PyJWT RS256/ES256).

Keep this module free of top-level heavy imports (``jwt``, ``cryptography``,
``httpx``) so default desktop cold-start pays zero import cost when OIDC is
disabled.
"""

from __future__ import annotations

import base64
from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from typing import Any
from urllib.parse import urlencode, urlsplit

from deeptutor.multi_user.identity import provision_oidc_user
from deeptutor.multi_user.models import Role
from deeptutor.utils.net_guard import validate_outbound_url

logger = logging.getLogger(__name__)

OIDC_STATE_COOKIE = "dt_oidc_state"
_ALLOWED_ID_TOKEN_ALGS = frozenset({"RS256", "ES256"})
_STATE_TTL_SECONDS = 600.0
_MAX_CONSUMED_STATES = 4096
_JWKS_TTL_SECONDS = 600.0
_JWKS_REFRESH_COOLDOWN_SECONDS = 10.0
_MAX_JWKS_CACHE_ENTRIES = 32
_MAX_DISCOVERY_CACHE_ENTRIES = 32

_EPHEMERAL_STATE_KEY = secrets.token_bytes(32)
_STATE_LOCK = threading.Lock()
_CONSUMED_STATES: OrderedDict[str, float] = OrderedDict()

_CACHE_LOCK = threading.Lock()
_DISCOVERY_CACHE: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
_JWKS_CACHE: OrderedDict[str, dict[str, Any]] = OrderedDict()


class OidcError(ValueError):
    """Raised when an OIDC discovery, state, token, or signature check fails."""


@dataclass(frozen=True, slots=True)
class OidcConfig:
    enabled: bool
    issuer_url: str
    client_id: str
    client_secret: str
    redirect_uri: str
    admin_group: str
    jit_provision: bool
    provider_label: str


def is_oidc_enabled() -> bool:
    """Fast env-only OIDC toggle check (zero heavy imports)."""
    return os.environ.get("LUCERN_OIDC_ENABLED", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def get_oidc_provider_label() -> str:
    """Fast env-only display label for the configured OIDC provider."""
    return os.environ.get("LUCERN_OIDC_LABEL", "").strip() or "OIDC"


def _resolve_oidc_client_secret() -> str:
    raw = os.environ.get("LUCERN_OIDC_CLIENT_SECRET", "").strip()
    if not raw:
        return ""
    if raw.startswith(("lucern-vault:", "lucern-dpapi:")):
        from deeptutor.utils.secrets_vault import get_vault

        return str(get_vault().unseal(raw, aad_scope="oidc_client_secret") or "")
    return raw


def get_oidc_config() -> OidcConfig:
    jit_raw = os.environ.get("LUCERN_OIDC_JIT_PROVISION", "true").strip().lower()
    return OidcConfig(
        enabled=is_oidc_enabled(),
        issuer_url=os.environ.get("LUCERN_OIDC_ISSUER_URL", "").strip().rstrip("/"),
        client_id=os.environ.get("LUCERN_OIDC_CLIENT_ID", "").strip(),
        client_secret=_resolve_oidc_client_secret(),
        redirect_uri=os.environ.get("LUCERN_OIDC_REDIRECT_URI", "").strip(),
        admin_group=os.environ.get("LUCERN_OIDC_ADMIN_GROUP", "").strip(),
        jit_provision=jit_raw not in {"0", "false", "no", "off"},
        provider_label=get_oidc_provider_label(),
    )


def clear_oidc_caches() -> None:
    """Reset in-memory discovery, JWKS, and consumed-state caches (for tests)."""
    with _STATE_LOCK:
        _CONSUMED_STATES.clear()
    with _CACHE_LOCK:
        _DISCOVERY_CACHE.clear()
        _JWKS_CACHE.clear()


def normalize_next_path(raw_next: str | None) -> str:
    """Restrict post-login redirect target to safe same-origin relative paths."""
    candidate = str(raw_next or "").strip()
    if not candidate:
        return "/"
    if any(ord(ch) < 32 for ch in candidate) or "\\" in candidate:
        return "/"
    if not candidate.startswith("/") or candidate.startswith("//"):
        return "/"
    try:
        parsed = urlsplit(candidate)
    except ValueError:
        return "/"
    if parsed.scheme or parsed.netloc:
        return "/"
    return candidate


def generate_pkce_pair() -> tuple[str, str]:
    """Generate RFC 7636 PKCE ``(code_verifier, S256_code_challenge)``."""
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    padded = text + "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def _state_signing_key() -> bytes:
    try:
        from deeptutor.services import auth as auth_service

        secret = str(getattr(auth_service, "AUTH_SECRET", "") or "")
        if secret:
            return hashlib.sha256(b"lucern-oidc-state:" + secret.encode("utf-8")).digest()
    except Exception:
        pass
    return _EPHEMERAL_STATE_KEY


def create_signed_state_bundle(
    next_path: str = "/",
    *,
    now: float | None = None,
) -> tuple[str, str, str, str]:
    """Create CSPRNG ``state``, ``nonce``, PKCE ``code_challenge``, and signed cookie."""
    moment = time.time() if now is None else float(now)
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    code_verifier, code_challenge = generate_pkce_pair()
    payload = {
        "state": state,
        "nonce": nonce,
        "cv": code_verifier,
        "next": normalize_next_path(next_path),
        "exp": moment + _STATE_TTL_SECONDS,
    }
    encoded = _b64url_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = hmac.new(_state_signing_key(), encoded.encode("ascii"), hashlib.sha256).digest()
    cookie_value = f"{encoded}.{_b64url_encode(sig)}"
    return state, nonce, code_challenge, cookie_value


def consume_signed_state_bundle(
    cookie_value: str,
    returned_state: str,
    *,
    now: float | None = None,
) -> dict[str, Any]:
    """Verify signed state cookie, enforce constant-time state match, and guard replay."""
    moment = time.time() if now is None else float(now)
    raw = str(cookie_value or "").strip()
    if "." not in raw:
        raise OidcError("Malformed OIDC state cookie")
    encoded, sig_b64 = raw.split(".", 1)
    if not encoded or not sig_b64:
        raise OidcError("Malformed OIDC state cookie")
    try:
        provided_sig = _b64url_decode(sig_b64)
        expected_sig = hmac.new(
            _state_signing_key(), encoded.encode("ascii"), hashlib.sha256
        ).digest()
    except Exception as exc:
        raise OidcError("Invalid OIDC state signature") from exc
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise OidcError("Invalid OIDC state signature")

    try:
        payload = json.loads(_b64url_decode(encoded).decode("utf-8"))
    except Exception as exc:
        raise OidcError("Corrupt OIDC state payload") from exc
    if not isinstance(payload, dict):
        raise OidcError("Corrupt OIDC state payload")

    try:
        exp = float(payload.get("exp") or 0.0)
    except (TypeError, ValueError) as exc:
        raise OidcError("Invalid OIDC state expiration") from exc
    if moment > exp:
        raise OidcError("OIDC login state expired")

    expected_state = str(payload.get("state") or "")
    actual_state = str(returned_state or "")
    if not expected_state or not actual_state or not secrets.compare_digest(expected_state, actual_state):
        raise OidcError("OIDC state mismatch")

    with _STATE_LOCK:
        expired_keys = [k for k, v in _CONSUMED_STATES.items() if v < moment]
        for k in expired_keys:
            _CONSUMED_STATES.pop(k, None)
        if expected_state in _CONSUMED_STATES:
            raise OidcError("OIDC state already consumed")
        _CONSUMED_STATES[expected_state] = exp
        while len(_CONSUMED_STATES) > _MAX_CONSUMED_STATES:
            _CONSUMED_STATES.popitem(last=False)

    return payload


def _validate_https_url(url: str, *, context: str) -> str:
    return validate_outbound_url(
        url,
        allowed_schemes=("https",),
        allow_private=False,
        resolve_dns=True,
        context=context,
    )


async def discover_oidc_metadata(
    issuer_url: str,
    *,
    transport: Any = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Fetch and SSRF-validate ``<issuer>/.well-known/openid-configuration``."""
    clean_issuer = _validate_https_url(issuer_url, context="OIDC issuer").rstrip("/")
    moment = time.monotonic() if now is None else float(now)

    if transport is None:
        with _CACHE_LOCK:
            cached = _DISCOVERY_CACHE.get(clean_issuer)
            if cached is not None and (moment - cached[0]) < _JWKS_TTL_SECONDS:
                _DISCOVERY_CACHE.move_to_end(clean_issuer)
                return dict(cached[1])

    import httpx

    discovery_url = f"{clean_issuer}/.well-known/openid-configuration"
    async with httpx.AsyncClient(
        trust_env=False,
        follow_redirects=False,
        timeout=10.0,
        transport=transport,
    ) as client:
        resp = await client.get(discovery_url)
    if resp.status_code != 200:
        raise OidcError(f"OIDC discovery failed with HTTP {resp.status_code}")
    try:
        meta = resp.json()
    except Exception as exc:
        raise OidcError("OIDC discovery returned invalid JSON") from exc
    if not isinstance(meta, dict):
        raise OidcError("OIDC discovery response must be a JSON object")

    meta_issuer = str(meta.get("issuer") or "").strip().rstrip("/")
    if not meta_issuer or meta_issuer != clean_issuer:
        raise OidcError("OIDC discovery issuer mismatch")

    validated = dict(meta)
    for field in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        raw_endpoint = str(meta.get(field) or "").strip()
        validated[field] = _validate_https_url(raw_endpoint, context=f"OIDC {field}")

    if transport is None:
        with _CACHE_LOCK:
            _DISCOVERY_CACHE[clean_issuer] = (moment, dict(validated))
            _DISCOVERY_CACHE.move_to_end(clean_issuer)
            while len(_DISCOVERY_CACHE) > _MAX_DISCOVERY_CACHE_ENTRIES:
                _DISCOVERY_CACHE.popitem(last=False)

    return validated


async def get_jwks(
    jwks_uri: str,
    *,
    force_refresh: bool = False,
    transport: Any = None,
    now: float | None = None,
) -> list[dict[str, Any]]:
    """Fetch JWKS with 10-minute TTL cache and rate-limited unknown-``kid`` refresh."""
    clean_uri = _validate_https_url(jwks_uri, context="OIDC jwks_uri")
    moment = time.monotonic() if now is None else float(now)

    with _CACHE_LOCK:
        entry = _JWKS_CACHE.get(clean_uri)
        if entry is not None:
            age = moment - float(entry["fetched_at"])
            if not force_refresh and age < _JWKS_TTL_SECONDS:
                _JWKS_CACHE.move_to_end(clean_uri)
                return list(entry["keys"])
            if force_refresh:
                since_forced = moment - float(entry.get("last_forced_refresh_at") or 0.0)
                if since_forced < _JWKS_REFRESH_COOLDOWN_SECONDS:
                    _JWKS_CACHE.move_to_end(clean_uri)
                    return list(entry["keys"])

    import httpx

    async with httpx.AsyncClient(
        trust_env=False,
        follow_redirects=False,
        timeout=10.0,
        transport=transport,
    ) as client:
        resp = await client.get(clean_uri)
    if resp.status_code != 200:
        raise OidcError(f"OIDC JWKS fetch failed with HTTP {resp.status_code}")
    try:
        body = resp.json()
    except Exception as exc:
        raise OidcError("OIDC JWKS returned invalid JSON") from exc
    keys = body.get("keys") if isinstance(body, dict) else None
    if not isinstance(keys, list) or not keys:
        raise OidcError("OIDC JWKS payload contains no keys")
    valid_keys = [dict(item) for item in keys if isinstance(item, dict)]
    if not valid_keys:
        raise OidcError("OIDC JWKS payload contains no valid key objects")

    with _CACHE_LOCK:
        prev = _JWKS_CACHE.get(clean_uri) or {}
        last_forced = moment if force_refresh else float(prev.get("last_forced_refresh_at") or 0.0)
        _JWKS_CACHE[clean_uri] = {
            "keys": valid_keys,
            "fetched_at": moment,
            "last_forced_refresh_at": last_forced,
        }
        _JWKS_CACHE.move_to_end(clean_uri)
        while len(_JWKS_CACHE) > _MAX_JWKS_CACHE_ENTRIES:
            _JWKS_CACHE.popitem(last=False)

    return list(valid_keys)


def _match_jwk(keys: list[dict[str, Any]], kid: str | None) -> dict[str, Any] | None:
    if kid:
        for item in keys:
            if item.get("kid") == kid:
                return item
        return None
    if len(keys) == 1:
        return keys[0]
    return None


async def verify_id_token(
    id_token: str,
    *,
    expected_issuer: str,
    client_id: str,
    expected_nonce: str,
    jwks_uri: str,
    transport: Any = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Verify OIDC ID token signature (RS256/ES256 only), claims, and nonce."""
    import jwt

    token = str(id_token or "").strip()
    if not token:
        raise OidcError("Missing ID token")

    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise OidcError("Malformed ID token header") from exc

    alg = str(header.get("alg") or "")
    if alg not in _ALLOWED_ID_TOKEN_ALGS:
        raise OidcError(f"Disallowed OIDC ID token algorithm: {alg!r}")

    kid = header.get("kid")
    keys = await get_jwks(jwks_uri, force_refresh=False, transport=transport, now=now)
    jwk_dict = _match_jwk(keys, kid)
    if jwk_dict is None:
        keys = await get_jwks(jwks_uri, force_refresh=True, transport=transport, now=now)
        jwk_dict = _match_jwk(keys, kid)
    if jwk_dict is None:
        raise OidcError("Unknown OIDC signing key (kid)")

    try:
        signing_key = jwt.PyJWK.from_dict(jwk_dict).key
    except Exception as exc:
        raise OidcError("Invalid JWK signing key") from exc

    clean_issuer = expected_issuer.rstrip("/")
    try:
        claims = jwt.decode(
            token,
            key=signing_key,
            algorithms=list(_ALLOWED_ID_TOKEN_ALGS),
            audience=client_id,
            issuer=clean_issuer,
            options={
                "require": ["exp", "iat", "sub", "iss", "aud"],
                "verify_exp": True,
                "verify_iat": True,
                "verify_iss": True,
                "verify_aud": True,
                "verify_nbf": True,
            },
        )
    except jwt.PyJWTError as exc:
        raise OidcError(f"ID token verification failed: {exc}") from exc

    sub = str(claims.get("sub") or "").strip()
    if not sub:
        raise OidcError("OIDC ID token missing subject (sub)")

    aud_claim = claims.get("aud")
    if isinstance(aud_claim, list):
        azp = str(claims.get("azp") or "").strip()
        if azp and azp != client_id:
            raise OidcError("OIDC authorized party (azp) mismatch")

    token_nonce = claims.get("nonce")
    if not isinstance(token_nonce, str) or not expected_nonce or not secrets.compare_digest(
        token_nonce, expected_nonce
    ):
        raise OidcError("OIDC nonce mismatch")

    return dict(claims)


def _map_role_from_claims(claims: dict[str, Any], admin_group: str) -> Role:
    if not admin_group:
        return "user"
    groups = claims.get("groups")
    if isinstance(groups, list):
        for item in groups:
            if isinstance(item, str) and secrets.compare_digest(item, admin_group):
                return "admin"
    return "user"


async def begin_oidc_login(
    *,
    next_path: str | None = None,
    transport: Any = None,
) -> tuple[str, str]:
    """Start an OIDC PKCE login flow; return ``(authorization_url, signed_state_cookie)``."""
    cfg = get_oidc_config()
    if not cfg.enabled or not cfg.issuer_url or not cfg.client_id or not cfg.redirect_uri:
        raise OidcError("OIDC configuration is incomplete")

    meta = await discover_oidc_metadata(cfg.issuer_url, transport=transport)
    state, nonce, code_challenge, state_cookie = create_signed_state_bundle(
        normalize_next_path(next_path)
    )
    query = urlencode(
        {
            "response_type": "code",
            "scope": "openid profile email",
            "client_id": cfg.client_id,
            "redirect_uri": cfg.redirect_uri,
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
    )
    sep = "&" if "?" in meta["authorization_endpoint"] else "?"
    return f"{meta['authorization_endpoint']}{sep}{query}", state_cookie


async def complete_oidc_callback(
    *,
    code: str,
    state: str,
    state_cookie: str,
    transport: Any = None,
    now: float | None = None,
) -> tuple[str, dict[str, Any], str]:
    """Complete OIDC callback: validate state/PKCE, exchange code, verify ID token, provision user."""
    cfg = get_oidc_config()
    if not cfg.enabled or not cfg.issuer_url or not cfg.client_id or not cfg.redirect_uri:
        raise OidcError("OIDC configuration is incomplete")

    state_payload = consume_signed_state_bundle(state_cookie, state, now=now)
    meta = await discover_oidc_metadata(cfg.issuer_url, transport=transport, now=now)

    import httpx

    form_data: dict[str, str] = {
        "grant_type": "authorization_code",
        "code": str(code),
        "redirect_uri": cfg.redirect_uri,
        "client_id": cfg.client_id,
        "code_verifier": str(state_payload.get("cv") or ""),
    }
    if cfg.client_secret:
        form_data["client_secret"] = cfg.client_secret

    async with httpx.AsyncClient(
        trust_env=False,
        follow_redirects=False,
        timeout=10.0,
        transport=transport,
    ) as client:
        token_resp = await client.post(meta["token_endpoint"], data=form_data)
    if token_resp.status_code != 200:
        raise OidcError(f"OIDC token exchange failed with HTTP {token_resp.status_code}")
    try:
        token_json = token_resp.json()
    except Exception as exc:
        raise OidcError("OIDC token endpoint returned invalid JSON") from exc
    if not isinstance(token_json, dict) or not token_json.get("id_token"):
        raise OidcError("OIDC token response missing id_token")

    claims = await verify_id_token(
        str(token_json["id_token"]),
        expected_issuer=meta["issuer"],
        client_id=cfg.client_id,
        expected_nonce=str(state_payload.get("nonce") or ""),
        jwks_uri=meta["jwks_uri"],
        transport=transport,
        now=now,
    )

    sub = str(claims["sub"]).strip()
    oidc_sub = f"{str(meta['issuer']).rstrip('/')}|{sub}"
    preferred = str(
        claims.get("preferred_username") or claims.get("email") or claims.get("name") or sub
    ).strip()
    role = _map_role_from_claims(claims, cfg.admin_group)
    username, record = provision_oidc_user(oidc_sub, preferred, role=role)
    next_path = normalize_next_path(state_payload.get("next"))
    return username, record, next_path
