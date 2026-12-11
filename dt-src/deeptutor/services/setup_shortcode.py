"""Encrypted ``lucern://setup`` and ``LUCERN-SETUP-1:`` setup shortcode service.

Crypto contract:
- Format: ``version (1B = 1) || flags (1B) || salt (16B) || nonce (12B) || ciphertext_and_tag``
  encoded as unpadded URL-safe Base64.
- KDF: ``scrypt(pin.encode("utf-8"), salt=salt, n=32768, r=8, p=1, dklen=32)``
- Cipher: ``AES-256-GCM`` with ``AAD = b"lucern-setup:v1:p1"``
- Compression: ``zlib.compress(..., 9)`` with bounded decompression ``<= 64 KiB``.
- Security invariants:
  - ``mode == "key"`` enforces a 4..12 character PIN and ``flags & 0x01 == 1`` (rejecting
    plaintext key shortcodes).
  - Strict SSRF ``base_url`` validation: ``mode == "key"`` requires ``https://`` public
    hostnames via ``validate_outbound_url``; ``mode == "lan_proxy"`` strictly requires
    ``http://<rfc1918-private-ip>:<port>/api/family-proxy/v1``.
  - ``apply`` registers credentials with ``LIVE_SECRETS`` and persists via
    ``ModelCatalogService.apply(...)`` (sealing into ``SecretsVault``).
"""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import ipaddress
import json
import os
import re
import secrets
from typing import Any, Literal
from urllib.parse import parse_qs, urlsplit
import zlib

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from deeptutor.services.config import get_model_catalog_service
from deeptutor.services.lan_pairing import (
    DEFAULT_FAMILY_PROXY_REQ_LIMIT,
    discover_lan_ipv4_addresses,
    mint_family_proxy_device_token,
)
from deeptutor.services.llm.config import clear_llm_config_cache
from deeptutor.services.practice.family_proxy_server import ensure_family_proxy_server_started
from deeptutor.services.provider_registry import find_by_name
from deeptutor.services.settings.provider_edit import merge_provider_edit
from deeptutor.utils.net_guard import validate_outbound_url
from deeptutor.utils.secrets_vault import LIVE_SECRETS

SHORTCODE_VERSION = 1
FLAG_PIN_ENCRYPTED = 0x01
SCRYPT_N = 32768
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_MAXMEM = 64 * 1024 * 1024
SALT_BYTES = 16
NONCE_BYTES = 12
AAD = b"lucern-setup:v1:p1"
MAX_DECOMPRESSED_BYTES = 64 * 1024
MAX_RAW_CODE_LENGTH = 32 * 1024
TEXT_PREFIX = "LUCERN-SETUP-1:"

_RFC1918_NETWORKS = (
    ipaddress.IPv4Network("10.0.0.0/8"),
    ipaddress.IPv4Network("172.16.0.0/12"),
    ipaddress.IPv4Network("192.168.0.0/16"),
)

_OFFICIAL_HOSTS = frozenset(
    {
        "open.bigmodel.cn",
        "api.siliconflow.cn",
        "api.siliconflow.com",
        "dashscope.aliyuncs.com",
        "api-inference.modelscope.cn",
        "generativelanguage.googleapis.com",
        "api.groq.com",
        "openrouter.ai",
        "api.deepseek.com",
        "api.openai.com",
        "api.anthropic.com",
        "api.moonshot.cn",
        "ark.cn-beijing.volces.com",
    }
)

_MASTER_KEY_PATTERNS = (
    re.compile(r"^sk-admin-", re.IGNORECASE),
    re.compile(r"^sk-ant-admin", re.IGNORECASE),
    re.compile(r"^sk-svcacct-", re.IGNORECASE),
    re.compile(r"^sk-proj-", re.IGNORECASE),
    re.compile(r"^(?:admin|master|root)_", re.IGNORECASE),
)


class ShortcodeError(ValueError):
    """Structured setup shortcode error preserving ValueError compatibility."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(text: str) -> bytes:
    clean = str(text or "").strip()
    if not clean or not re.fullmatch(r"[A-Za-z0-9_-]+", clean):
        raise ShortcodeError("invalid_shortcode", "Malformed shortcode encoding")
    pad = "=" * (-len(clean) % 4)
    try:
        return base64.urlsafe_b64decode(clean + pad)
    except Exception as exc:
        raise ShortcodeError("invalid_shortcode", "Malformed base64url shortcode") from exc


def _derive_key(pin: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        pin.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=32,
        maxmem=SCRYPT_MAXMEM,
    )


def _validate_pin(pin: str) -> str:
    clean = str(pin or "")
    if not (4 <= len(clean) <= 12):
        raise ShortcodeError("invalid_pin_or_corrupt", "PIN must be 4 to 12 characters")
    return clean


def mask_key_hint(raw_key: str) -> str:
    key = str(raw_key or "").strip()
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:4]}...{key[-4:]}"


def is_master_key(api_key: str) -> bool:
    key = str(api_key or "").strip()
    return any(pattern.search(key) for pattern in _MASTER_KEY_PATTERNS)


def is_official_provider_host(base_url: str) -> bool:
    try:
        host = (urlsplit(base_url).hostname or "").strip().lower().rstrip(".")
    except ValueError:
        return False
    if not host:
        return False
    return any(host == official or host.endswith("." + official) for official in _OFFICIAL_HOSTS)


def validate_shortcode_base_url(
    base_url: str,
    *,
    mode: Literal["key", "lan_proxy"],
) -> str:
    clean = str(base_url or "").strip()
    if mode == "key":
        try:
            return validate_outbound_url(
                clean,
                allowed_schemes=("https",),
                allow_private=False,
                resolve_dns=False,
                context="Shortcode base_url",
            )
        except ValueError as exc:
            raise ShortcodeError("unsafe_base_url", str(exc)) from exc

    if mode != "lan_proxy":
        raise ShortcodeError("invalid_shortcode", "Unsupported shortcode mode")

    if not clean:
        raise ShortcodeError("unsafe_base_url", "LAN proxy base_url is required")
    try:
        parsed = urlsplit(clean)
    except ValueError as exc:
        raise ShortcodeError("unsafe_base_url", "Malformed LAN proxy base_url") from exc

    if (
        parsed.scheme.lower() != "http"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or not parsed.hostname
        or not parsed.port
    ):
        raise ShortcodeError(
            "unsafe_base_url",
            "LAN proxy base_url must be http://<private-ip>:<port>/api/family-proxy/v1",
        )
    host = parsed.hostname.strip()
    try:
        ip_obj = ipaddress.IPv4Address(host)
    except ValueError as exc:
        raise ShortcodeError(
            "unsafe_base_url",
            "LAN proxy base_url must use a literal RFC1918 private IPv4 address",
        ) from exc

    if (
        ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_unspecified
        or not any(ip_obj in net for net in _RFC1918_NETWORKS)
    ):
        raise ShortcodeError(
            "unsafe_base_url",
            "LAN proxy base_url must target a private RFC1918 LAN IPv4 address",
        )

    normalized_path = "/" + parsed.path.strip("/")
    if normalized_path != "/api/family-proxy/v1":
        raise ShortcodeError(
            "unsafe_base_url",
            "LAN proxy base_url path must be /api/family-proxy/v1",
        )
    return f"http://{ip_obj}:{parsed.port}/api/family-proxy/v1"


def _bounded_zlib_decompress(data: bytes, max_bytes: int = MAX_DECOMPRESSED_BYTES) -> bytes:
    decompressor = zlib.decompressobj()
    try:
        out = decompressor.decompress(data, max_bytes + 1)
        if len(out) > max_bytes or decompressor.unconsumed_tail:
            raise ShortcodeError(
                "invalid_shortcode",
                "Decompressed shortcode payload exceeds 64 KiB safety limit",
            )
        tail = decompressor.flush(max_bytes + 1 - len(out))
        out += tail
        if len(out) > max_bytes:
            raise ShortcodeError(
                "invalid_shortcode",
                "Decompressed shortcode payload exceeds 64 KiB safety limit",
            )
        return out
    except ShortcodeError:
        raise
    except zlib.error as exc:
        raise ShortcodeError("invalid_pin_or_corrupt", "Corrupted shortcode payload") from exc


def extract_encoded_blob(raw_code: str) -> str:
    text = str(raw_code or "").strip()
    if not text or len(text) > MAX_RAW_CODE_LENGTH:
        raise ShortcodeError("invalid_shortcode", "Empty or oversized setup shortcode")
    if text.upper().startswith(TEXT_PREFIX):
        blob = text[len(TEXT_PREFIX) :].strip()
        if not blob:
            raise ShortcodeError("invalid_shortcode", "Missing shortcode payload")
        return blob
    if text.lower().startswith("lucern://"):
        parsed = urlsplit(text)
        if parsed.scheme.lower() != "lucern" or parsed.netloc.lower() != "setup":
            raise ShortcodeError("invalid_shortcode", "Unsupported lucern:// deep-link action")
        params = parse_qs(parsed.query, keep_blank_values=False)
        version_vals = params.get("v")
        if version_vals and version_vals[0] != str(SHORTCODE_VERSION):
            raise ShortcodeError("invalid_shortcode", "Unsupported setup shortcode version")
        data_vals = params.get("d")
        if not data_vals or not data_vals[0]:
            raise ShortcodeError("invalid_shortcode", "Missing setup shortcode data parameter")
        return data_vals[0]
    raise ShortcodeError(
        "invalid_shortcode",
        "Shortcode must begin with lucern://setup? or LUCERN-SETUP-1:",
    )


def encode_setup_shortcode(
    *,
    mode: Literal["key", "lan_proxy"],
    pin: str,
    provider: str,
    model: str,
    base_url: str = "",
    api_key: str = "",
    daily_soft_cap: int = DEFAULT_FAMILY_PROXY_REQ_LIMIT,
    expires_in_days: int = 30,
    allowed_models: list[str] | None = None,
) -> dict[str, Any]:
    """Encrypt a setup payload into ``lucern://setup?v=1&d=...`` and ``LUCERN-SETUP-1:...``."""
    clean_pin = _validate_pin(pin)
    clean_model = str(model or "").strip()
    if not clean_model:
        raise ShortcodeError("invalid_shortcode", "model is required")
    clean_provider = str(provider or "").strip() or ("family_proxy" if mode == "lan_proxy" else "custom")

    days = max(1, min(365, int(expires_in_days)))
    cap = max(1, min(5000, int(daily_soft_cap or DEFAULT_FAMILY_PROXY_REQ_LIMIT)))
    expires_at_dt = datetime.now(timezone.utc) + timedelta(days=days)
    expires_at = expires_at_dt.isoformat()

    clean_allowed = [
        str(m or "").strip() for m in (allowed_models or []) if str(m or "").strip()
    ]
    if clean_model not in clean_allowed:
        clean_allowed = [clean_model, *clean_allowed]

    warnings: list[str] = []
    if mode == "key":
        clean_key = str(api_key or "").strip()
        if not clean_key:
            raise ShortcodeError("invalid_shortcode", "api_key is required when mode='key'")
        validated_url = validate_shortcode_base_url(base_url, mode="key")
        if is_master_key(clean_key):
            warnings.append("master_key_detected")
        if not is_official_provider_host(validated_url):
            warnings.append("untrusted_base_url")
    elif mode == "lan_proxy":
        clean_provider = "family_proxy"
        clean_key = str(api_key or "").strip()
        port = ensure_family_proxy_server_started()
        if not clean_key:
            minted = mint_family_proxy_device_token(
                device_name="Family Proxy Child",
                allowed_models=clean_allowed,
                daily_req_limit=cap,
                expires_in_hours=days * 24,
            )
            clean_key = minted["token"]
            expires_at = str(minted["expires_at"])
        if not str(base_url or "").strip():
            lan_ips = discover_lan_ipv4_addresses()
            if not lan_ips:
                raise ShortcodeError(
                    "unsafe_base_url",
                    "No private LAN IPv4 address detected; specify base_url explicitly",
                )
            base_url = f"http://{lan_ips[0]}:{port}/api/family-proxy/v1"
        validated_url = validate_shortcode_base_url(base_url, mode="lan_proxy")
    else:
        raise ShortcodeError("invalid_shortcode", "mode must be 'key' or 'lan_proxy'")

    LIVE_SECRETS.register(clean_key)

    payload_obj: dict[str, Any] = {
        "mode": mode,
        "provider": clean_provider,
        "model": clean_model,
        "base_url": validated_url,
        "api_key": clean_key,
        "daily_soft_cap": cap,
        "allowed_models": clean_allowed,
        "exp": expires_at,
    }
    raw_json = json.dumps(payload_obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    compressed = zlib.compress(raw_json, 9)
    salt = secrets.token_bytes(SALT_BYTES)
    nonce = secrets.token_bytes(NONCE_BYTES)
    aes_key = _derive_key(clean_pin, salt)
    ciphertext = AESGCM(aes_key).encrypt(nonce, compressed, AAD)

    envelope = bytes([SHORTCODE_VERSION, FLAG_PIN_ENCRYPTED]) + salt + nonce + ciphertext
    encoded = _b64u_encode(envelope)
    return {
        "uri": f"lucern://setup?v={SHORTCODE_VERSION}&d={encoded}",
        "shortcode": f"{TEXT_PREFIX}{encoded}",
        "key_hint": mask_key_hint(clean_key),
        "warnings": warnings,
        "expires_at": expires_at,
    }


def _decrypt_and_validate(raw_code: str, pin: str) -> dict[str, Any]:
    blob_b64 = extract_encoded_blob(raw_code)
    envelope = _b64u_decode(blob_b64)
    if len(envelope) < 2 + SALT_BYTES + NONCE_BYTES + 16:
        raise ShortcodeError("invalid_shortcode", "Setup shortcode is truncated")

    version = envelope[0]
    flags = envelope[1]
    if version != SHORTCODE_VERSION:
        raise ShortcodeError("invalid_shortcode", "Unsupported setup shortcode version")

    if (flags & FLAG_PIN_ENCRYPTED) == 0:
        raise ShortcodeError(
            "plaintext_key_forbidden",
            "Plaintext setup shortcodes are forbidden; PIN-encrypted shortcodes are required",
        )

    clean_pin = _validate_pin(pin)
    salt_end = 2 + SALT_BYTES
    nonce_end = salt_end + NONCE_BYTES
    salt = envelope[2:salt_end]
    nonce = envelope[salt_end:nonce_end]
    ciphertext = envelope[nonce_end:]

    aes_key = _derive_key(clean_pin, salt)
    try:
        compressed = AESGCM(aes_key).decrypt(nonce, ciphertext, AAD)
    except InvalidTag as exc:
        raise ShortcodeError("invalid_pin_or_corrupt", "Incorrect PIN or corrupted shortcode") from exc

    raw_json = _bounded_zlib_decompress(compressed, MAX_DECOMPRESSED_BYTES)
    try:
        payload = json.loads(raw_json.decode("utf-8"))
    except Exception as exc:
        raise ShortcodeError("invalid_pin_or_corrupt", "Malformed decrypted payload") from exc
    if not isinstance(payload, dict):
        raise ShortcodeError("invalid_shortcode", "Invalid decrypted payload shape")

    mode = str(payload.get("mode") or "").strip()
    if mode not in ("key", "lan_proxy"):
        raise ShortcodeError("invalid_shortcode", "Unsupported setup shortcode mode")

    provider = str(payload.get("provider") or "").strip() or (
        "family_proxy" if mode == "lan_proxy" else "custom"
    )
    model = str(payload.get("model") or "").strip()
    api_key = str(payload.get("api_key") or "").strip()
    if not model or not api_key:
        raise ShortcodeError("invalid_shortcode", "Shortcode is missing model or credential")

    LIVE_SECRETS.register(api_key)
    validated_url = validate_shortcode_base_url(
        str(payload.get("base_url") or ""),
        mode=mode,  # type: ignore[arg-type]
    )

    exp_raw = str(payload.get("exp") or "").strip()
    if not exp_raw:
        raise ShortcodeError("invalid_shortcode", "Shortcode is missing expiry timestamp")
    try:
        exp_dt = datetime.fromisoformat(exp_raw)
    except ValueError as exc:
        raise ShortcodeError("invalid_shortcode", "Invalid shortcode expiry timestamp") from exc
    if exp_dt.tzinfo is None:
        exp_dt = exp_dt.replace(tzinfo=timezone.utc)
    if exp_dt.astimezone(timezone.utc) <= datetime.now(timezone.utc):
        raise ShortcodeError("expired_shortcode", "This setup shortcode has expired")

    allowed_models = [
        str(m or "").strip()
        for m in (payload.get("allowed_models") or [model])
        if str(m or "").strip()
    ]
    if model not in allowed_models:
        allowed_models.insert(0, model)

    daily_soft_cap = payload.get("daily_soft_cap")
    cap = int(daily_soft_cap) if isinstance(daily_soft_cap, int) else None

    warnings: list[str] = []
    official = True
    if mode == "key":
        if is_master_key(api_key):
            warnings.append("master_key_detected")
        official = is_official_provider_host(validated_url)
        if not official:
            warnings.append("untrusted_base_url")

    return {
        "mode": mode,
        "provider": provider,
        "model": model,
        "base_url": validated_url,
        "api_key": api_key,
        "is_official_host": official,
        "key_hint": mask_key_hint(api_key),
        "daily_soft_cap": cap,
        "expires_at": exp_dt.astimezone(timezone.utc).isoformat(),
        "expired": False,
        "allowed_models": allowed_models,
        "warnings": warnings,
    }


def preview_setup_shortcode(*, raw_code: str, pin: str) -> dict[str, Any]:
    """Decrypt and validate a setup shortcode without returning the raw API key."""
    data = _decrypt_and_validate(raw_code, pin)
    return {
        "valid": True,
        "mode": data["mode"],
        "provider": data["provider"],
        "model": data["model"],
        "base_url": data["base_url"],
        "is_official_host": data["is_official_host"],
        "key_hint": data["key_hint"],
        "daily_soft_cap": data["daily_soft_cap"],
        "expires_at": data["expires_at"],
        "expired": data["expired"],
        "allowed_models": data["allowed_models"],
        "warnings": data["warnings"],
    }


def apply_setup_shortcode(
    *,
    raw_code: str,
    pin: str,
    activate: bool = True,
) -> dict[str, Any]:
    """Decrypt, register with ``LIVE_SECRETS``, and apply to ``model_catalog.json`` + vault."""
    data = _decrypt_and_validate(raw_code, pin)
    mode = data["mode"]
    provider = data["provider"]
    model = data["model"]
    base_url = data["base_url"]
    api_key = data["api_key"]
    LIVE_SECRETS.register(api_key)

    if mode == "lan_proxy":
        profile_id = "shortcode-family-proxy"
        binding = "openai"
        display_name = "Family Proxy"
        models = [
            {
                "id": f"{profile_id}-{idx}",
                "name": m,
                "model": m,
            }
            for idx, m in enumerate(data["allowed_models"] or [model])
        ]
        active_model_id = models[0]["id"]
    else:
        slug = re.sub(r"[^a-z0-9_-]+", "-", provider.lower()).strip("-") or "custom"
        profile_id = f"shortcode-{slug}"
        spec = find_by_name(provider)
        binding = spec.name if spec else "openai"
        display_name = f"{spec.label if spec else provider} (Setup)"
        active_model_id = f"{profile_id}-model"
        models = [
            {
                "id": active_model_id,
                "name": model,
                "model": model,
            }
        ]

    profile = {
        "id": profile_id,
        "name": display_name,
        "binding": binding,
        "provider": provider,
        "base_url": base_url,
        "api_key": api_key,
        "api_version": "",
        "models": models,
    }

    service = get_model_catalog_service()
    current = service.load()
    proposed = merge_provider_edit(
        current,
        "llm",
        profile,
        active_model_id=active_model_id,
        activate=activate,
    )
    service.apply(proposed)
    clear_llm_config_cache()
    if os.environ.get("DEEPTUTOR_LLM_CACHE_RESET_NEEDED", "1") == "1":
        try:
            from deeptutor.services.llm.client import reset_llm_client

            reset_llm_client()
        except Exception:
            pass

    return {
        "ok": True,
        "mode": mode,
        "provider": provider,
        "model": model,
        "profile_id": profile_id,
        "key_hint": data["key_hint"],
    }
