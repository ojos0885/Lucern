"""Voice endpoints — text-to-speech, speech-to-text, and on-demand offline voice packs.

These are thin HTTP surfaces over :mod:`deeptutor.services.voice`. Config comes
from the admin-managed model catalog (``services.tts`` / ``services.stt``), so
voice is shared infrastructure like embedding/search — any authenticated user
may call it; it is not gated by per-user LLM grants. Local offline TTS
(``local_onnx`` / ``os_native``) is exempt from daily cloud voice quotas.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field

from deeptutor.api.contracts.media import WireResponse, media_response
from deeptutor.api.routers.auth import require_admin
from deeptutor.api.routers.settings_domains import common
from deeptutor.services.voice import (
    VoiceProviderError,
    synthesize_speech,
    transcribe_audio,
)
from deeptutor.services.voice.audio import _parse_pcm_content_type, _pcm16_to_wav
from deeptutor.services.voice.base import VoiceProviderHTTPError, VoiceProviderTimeout
from deeptutor.services.voice.config import validate_loopback_tts_url
from deeptutor.services.voice.local_packs import (
    DEFAULT_VOICE_PACK_ID,
    cancel_local_voice_pack_install,
    is_local_voice_pack_ready,
    list_local_voice_packs,
    start_local_voice_pack_install,
    uninstall_local_voice_pack,
)

logger = logging.getLogger(__name__)

router = APIRouter()

# Guard against pathological uploads (the providers cap well below this anyway).
_MAX_AUDIO_BYTES = 25 * 1024 * 1024  # 25 MB, matching OpenAI's limit.
_LOCAL_OFFLINE_PROVIDERS = frozenset({"local_onnx", "os_native"})
_STRUCTURE_LLM_TIMEOUT_SECONDS = 4.0


def _reserve_learner_voice_call() -> None:
    from datetime import datetime, timezone
    import os

    from deeptutor.multi_user.learning_access import current_learning_policy
    from deeptutor.multi_user.paths import get_account_path_service
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    if current_learning_policy() is None:
        return
    try:
        limit = max(0, int(os.environ.get("DEEPTUTOR_LEARNER_DAILY_VOICE_CALLS", "100")))
    except ValueError:
        limit = 100
    day = datetime.now(timezone.utc).date().isoformat()
    account_dir = get_account_path_service().get_settings_dir()
    account_dir.mkdir(parents=True, exist_ok=True)
    with open_sqlite(account_dir / "voice_usage.sqlite3") as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS daily_calls (day TEXT PRIMARY KEY, used INTEGER NOT NULL)"
        )
        conn.execute("DELETE FROM daily_calls WHERE day < ?", (day,))
        conn.execute("INSERT OR IGNORE INTO daily_calls VALUES (?, 0)", (day,))
        reserved = conn.execute(
            "UPDATE daily_calls SET used=used+1 WHERE day=? AND used<?", (day, limit)
        )
        if not reserved.rowcount:
            raise HTTPException(status_code=429, detail="Daily voice allowance reached")


def _is_loopback_tts_url(base_url: str) -> bool:
    """Return True when ``base_url`` targets a loopback host."""
    from deeptutor.services.model_network import is_loopback_host

    raw = (base_url or "").strip()
    if not raw:
        return False
    try:
        host = urlsplit(raw).hostname
    except ValueError:
        return False
    return is_loopback_host(host)


def _classify_tts_tier(provider_name: str, base_url: str) -> Literal["cloud", "local_onnx", "local_openai", "os_native"]:
    if provider_name == "local_onnx":
        return "local_onnx"
    if provider_name == "os_native":
        return "os_native"
    if provider_name == "local_openai_tts" or (
        provider_name in {"custom", "vllm", "openai"} and _is_loopback_tts_url(base_url)
    ):
        return "local_openai"
    return "cloud"


def _resolve_tts_tier(text_hint: str = "") -> Literal["cloud", "local_onnx", "local_openai", "os_native"]:
    try:
        from deeptutor.services.config.provider_runtime import resolve_tts_runtime_config

        cfg = resolve_tts_runtime_config(allow_offline_fallback=True, text_hint=text_hint)
        provider_name = str(getattr(cfg, "provider_name", "") or "").strip()
        base_url = str(getattr(cfg, "base_url", "") or "").strip()
        return _classify_tts_tier(provider_name, base_url)
    except Exception:
        return "cloud"


def _active_tts_is_local(text_hint: str = "") -> bool:
    """Return True when the resolved TTS provider runs 100% locally (exempt from cloud quota)."""
    try:
        from deeptutor.services.config.provider_runtime import resolve_tts_runtime_config

        cfg = resolve_tts_runtime_config(allow_offline_fallback=True, text_hint=text_hint)
        provider_name = str(getattr(cfg, "provider_name", "") or "").strip()
        base_url = str(getattr(cfg, "base_url", "") or "").strip()
        return provider_name in _LOCAL_OFFLINE_PROVIDERS or (
            _classify_tts_tier(provider_name, base_url) == "local_openai"
        )
    except Exception:
        return False


def _stt_config_is_local(cfg: Any) -> bool:
    """Return True when the resolved STT config targets a local/loopback endpoint."""
    from deeptutor.services.config.provider_runtime import STT_PROVIDERS
    from deeptutor.services.llm.utils import CLOUD_DOMAINS, is_local_llm_server
    from deeptutor.services.model_network import is_loopback_host

    provider_name = str(getattr(cfg, "provider_name", "") or "").strip()
    spec = STT_PROVIDERS.get(provider_name)
    base_url = str(getattr(cfg, "base_url", "") or "").strip()
    if base_url:
        try:
            host = urlsplit(base_url).hostname
        except ValueError:
            host = None
        if is_loopback_host(host) or is_local_llm_server(base_url, allow_private=True):
            return True
        if any(domain in base_url.lower() for domain in CLOUD_DOMAINS):
            return False
    return bool(spec is not None and getattr(spec, "is_local", False))


def _active_stt_is_local() -> bool:
    """Return True when the active STT provider runs on a local/loopback endpoint."""
    try:
        from deeptutor.services.config.provider_runtime import resolve_stt_runtime_config

        cfg = resolve_stt_runtime_config()
        return _stt_config_is_local(cfg)
    except Exception:
        return False


class VoiceCapabilitiesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tts_configured: bool
    tts_free_fallback: bool
    stt_configured: bool
    offline_mode: bool = False
    local_pack_ready: bool = False
    os_native_available: bool = False
    active_tier: Literal["cloud", "local_onnx", "local_openai", "os_native", "none"] = "none"
    active_voice_quality: Literal[
        "neural_cloud", "local_neural", "local_openai_endpoint", "os_robotic", "none"
    ] = "none"
    active_tts_label: str = ""
    reusable_tts_providers: list[dict[str, Any]] = Field(default_factory=list)
    stt_tier: Literal["cloud", "local_endpoint", "browser_fallback", "none"] = "none"
    stt_is_local: bool = False
    stt_provider_label: str = ""


class QuickEnableVoiceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    mode: Literal["reuse_key", "local_openai_tts"]
    provider: str | None = None
    model: str | None = None
    base_url: str | None = None
    voice: str | None = None
    response_format: str | None = None


class QuickEnableVoiceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["enabled"] = "enabled"
    mode: Literal["reuse_key", "local_openai_tts"]
    provider: str
    profile_id: str
    model_id: str
    model: str
    active_tier: Literal["cloud", "local_onnx", "local_openai", "os_native", "none"]
    active_voice_quality: Literal[
        "neural_cloud", "local_neural", "local_openai_endpoint", "os_robotic", "none"
    ]
    active_tts_label: str


class LocalVoiceDisplayName(BaseModel):
    model_config = ConfigDict(extra="forbid")

    zh: str
    en: str


class LocalVoiceEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    lang: str
    gender: str
    file: str


class LocalVoicePackFileEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    relative_path: str
    size_bytes: int
    sha256: str


class LocalVoicePackRuntimeState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["not_installed", "downloading", "verifying", "ready", "corrupted", "removing"]
    downloaded_bytes: int = 0
    verified_at: str | None = None
    error_code: str | None = None


class LocalVoicePackItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: int = 1
    asset_domain: str = "voice_tts"
    pack_id: str
    display_name: LocalVoiceDisplayName
    engine: str
    license_spdx: str
    gpl_free_verified: bool
    revision: str
    source_repo: str
    mirrors: list[str]
    total_bytes: int
    min_ram_gb: int
    sample_rate: int
    languages: list[str]
    voices: list[LocalVoiceEntry]
    files: list[LocalVoicePackFileEntry]
    install_dir_rel: str
    runtime_state: LocalVoicePackRuntimeState


class LocalVoicePacksListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    packs: list[LocalVoicePackItem]
    onnx_runtime_available: bool
    os_native_available: bool


def _to_pack_model(raw: dict[str, Any]) -> LocalVoicePackItem:
    return LocalVoicePackItem(
        schema_version=int(raw.get("schema_version", 1)),
        asset_domain=str(raw.get("asset_domain", "voice_tts")),
        pack_id=str(raw["pack_id"]),
        display_name=LocalVoiceDisplayName(**raw["display_name"]),
        engine=str(raw["engine"]),
        license_spdx=str(raw["license_spdx"]),
        gpl_free_verified=bool(raw.get("gpl_free_verified", True)),
        revision=str(raw["revision"]),
        source_repo=str(raw["source_repo"]),
        mirrors=[str(m) for m in (raw.get("mirrors") or [])],
        total_bytes=int(raw.get("total_bytes") or 0),
        min_ram_gb=int(raw.get("min_ram_gb") or 8),
        sample_rate=int(raw.get("sample_rate") or 24000),
        languages=[str(lang) for lang in (raw.get("languages") or [])],
        voices=[LocalVoiceEntry(**v) for v in (raw.get("voices") or [])],
        files=[LocalVoicePackFileEntry(**f) for f in (raw.get("files") or [])],
        install_dir_rel=str(raw.get("install_dir_rel") or ""),
        runtime_state=LocalVoicePackRuntimeState(**raw["runtime_state"]),
    )


_REUSABLE_TTS_DEFAULTS: dict[str, tuple[str, str]] = {
    "siliconflow": ("FunAudioLLM/CosyVoice2-0.5B", "FunAudioLLM/CosyVoice2-0.5B:anna"),
    "dashscope": ("qwen3-tts-flash", "Cherry"),
}


def _canonical_reusable_tts_provider(
    raw_name: str | None, base_url: str = ""
) -> Literal["siliconflow", "dashscope"] | None:
    name = str(raw_name or "").strip().lower().replace("-", "_")
    if name == "siliconflow":
        return "siliconflow"
    if name in {"dashscope", "aliyun", "bailian"}:
        return "dashscope"
    lower_url = (base_url or "").strip().lower()
    if "siliconflow.cn" in lower_url:
        return "siliconflow"
    if "dashscope" in lower_url or "aliyuncs.com" in lower_url:
        return "dashscope"
    return None


def _usable_secret(raw_key: Any) -> str:
    from deeptutor.services.config.model_catalog import CATALOG_SECRET_MASK
    from deeptutor.services.keypool import primary_api_key

    key = primary_api_key(raw_key)
    if not key or key == CATALOG_SECRET_MASK:
        return ""
    return key


def _find_reusable_tts_credential(
    catalog: dict[str, Any], target_provider: Literal["siliconflow", "dashscope"]
) -> tuple[str, str, str, str] | None:
    """Locate a saved credential for ``target_provider`` without exposing it to callers."""
    for conn in catalog.get("connections") or []:
        if not isinstance(conn, dict):
            continue
        base_url = str(conn.get("base_url") or "").strip()
        if _canonical_reusable_tts_provider(conn.get("provider"), base_url) != target_provider:
            continue
        key = _usable_secret(conn.get("api_key"))
        if key:
            label = str(conn.get("name") or conn.get("provider") or target_provider).strip()
            return key, base_url, "connection", label

    from deeptutor.services.config.provider_links import resolve_profile_provider

    services = catalog.get("services") or {}
    for svc_name in ("tts", "llm", "task", "embedding", "stt", "imagegen", "videogen", "search"):
        bucket = services.get(svc_name) or {}
        for profile in bucket.get("profiles") or []:
            if not isinstance(profile, dict):
                continue
            try:
                resolved = resolve_profile_provider(catalog, svc_name, profile)
            except Exception:
                resolved = profile
            raw_provider = resolved.get("binding") or resolved.get("provider") or profile.get("binding")
            base_url = str(resolved.get("base_url") or profile.get("base_url") or "").strip()
            if _canonical_reusable_tts_provider(raw_provider, base_url) != target_provider:
                continue
            key = _usable_secret(resolved.get("api_key")) or _usable_secret(profile.get("api_key"))
            if key:
                label = str(resolved.get("name") or profile.get("name") or target_provider).strip()
                return key, base_url, svc_name, label
    return None


def _discover_reusable_tts_providers(catalog: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    from deeptutor.services.config.model_catalog import get_model_catalog_service
    from deeptutor.services.config.provider_runtime import TTS_PROVIDERS

    try:
        loaded = catalog if catalog is not None else get_model_catalog_service().load()
    except Exception:
        return []
    if not isinstance(loaded, dict):
        return []
    discovered: list[dict[str, Any]] = []
    for provider in ("siliconflow", "dashscope"):
        match = _find_reusable_tts_credential(loaded, provider)
        if match is None:
            continue
        _key, _url, source_service, source_label = match
        rec_model, rec_voice = _REUSABLE_TTS_DEFAULTS[provider]
        discovered.append(
            {
                "provider": provider,
                "label": TTS_PROVIDERS[provider].label,
                "has_saved_key": True,
                "recommended_model": rec_model,
                "recommended_voice": rec_voice,
                "source_service": source_service,
                "source_label": source_label,
            }
        )
    return discovered


def _dashscope_tts_base_url(source_url: str, default_url: str) -> str:
    raw = (source_url or "").strip()
    if not raw:
        return default_url
    try:
        parsed = urlsplit(raw)
        host = (parsed.hostname or "").lower()
    except ValueError:
        return default_url
    if host in {"dashscope-intl.aliyuncs.com", "dashscope-us.aliyuncs.com"} or host.endswith(
        ".maas.aliyuncs.com"
    ):
        return f"{parsed.scheme or 'https'}://{parsed.netloc}/api/v1"
    return default_url


def _voice_quality_for_tier(
    tier: Literal["cloud", "local_onnx", "local_openai", "os_native", "none"],
) -> Literal["neural_cloud", "local_neural", "local_openai_endpoint", "os_robotic", "none"]:
    if tier == "cloud":
        return "neural_cloud"
    if tier == "local_onnx":
        return "local_neural"
    if tier == "local_openai":
        return "local_openai_endpoint"
    if tier == "os_native":
        return "os_robotic"
    return "none"


@router.get("/capabilities", response_model=VoiceCapabilitiesResponse)
def get_voice_capabilities() -> VoiceCapabilitiesResponse:
    """Report backend TTS/STT readiness, offline mode, and active local TTS/STT tiers."""
    from deeptutor.services.config.provider_runtime import (
        STT_PROVIDERS,
        TTS_PROVIDERS,
        _is_offline_mode_enabled,
        resolve_stt_runtime_config,
        resolve_tts_runtime_config,
    )
    from deeptutor.services.voice.probes import (
        is_local_onnx_runtime_available,
        is_os_native_tts_supported,
    )

    offline_mode = _is_offline_mode_enabled()
    local_pack_ready = is_local_onnx_runtime_available() and is_local_voice_pack_ready(
        DEFAULT_VOICE_PACK_ID
    )
    os_native_available = is_os_native_tts_supported()

    tts_configured = False
    stt_configured = False
    active_tier: Literal["cloud", "local_onnx", "local_openai", "os_native", "none"] = "none"
    active_tts_label = ""
    try:
        explicit = resolve_tts_runtime_config(allow_offline_fallback=False)
        tts_configured = True
        provider_name = str(getattr(explicit, "provider_name", "") or "").strip()
        base_url = str(getattr(explicit, "base_url", "") or "").strip()
        model_name = str(getattr(explicit, "model", "") or "").strip()
        spec = TTS_PROVIDERS.get(provider_name)
        provider_label = spec.label if spec is not None else provider_name
        if provider_name == "local_onnx":
            active_tier = "local_onnx"
            active_tts_label = f"{provider_label} ({model_name})" if model_name else provider_label
        elif provider_name == "os_native":
            active_tier = "os_native"
            active_tts_label = provider_label
        elif offline_mode:
            if local_pack_ready:
                active_tier = "local_onnx"
                active_tts_label = TTS_PROVIDERS["local_onnx"].label
            elif os_native_available:
                active_tier = "os_native"
                active_tts_label = TTS_PROVIDERS["os_native"].label
            else:
                active_tier = "none"
                active_tts_label = ""
        else:
            active_tier = _classify_tts_tier(provider_name, base_url)
            active_tts_label = f"{provider_label} ({model_name})" if model_name else provider_label
    except Exception:
        tts_configured = False
        if local_pack_ready:
            active_tier = "local_onnx"
            active_tts_label = TTS_PROVIDERS["local_onnx"].label
        elif os_native_available:
            active_tier = "os_native"
            active_tts_label = TTS_PROVIDERS["os_native"].label

    active_voice_quality = _voice_quality_for_tier(active_tier)
    reusable_tts_providers = _discover_reusable_tts_providers()

    stt_tier: Literal["cloud", "local_endpoint", "browser_fallback", "none"] = "none"
    stt_is_local = False
    stt_provider_label = ""
    try:
        stt_cfg = resolve_stt_runtime_config()
        stt_configured = True
        stt_is_local = _stt_config_is_local(stt_cfg)
        stt_tier = "local_endpoint" if stt_is_local else "cloud"
        spec = STT_PROVIDERS.get(stt_cfg.provider_name)
        stt_provider_label = spec.label if spec is not None else stt_cfg.provider_name
    except Exception:
        stt_configured = False
        stt_tier = "none"
        stt_is_local = False
        stt_provider_label = ""

    return VoiceCapabilitiesResponse(
        tts_configured=tts_configured,
        tts_free_fallback=bool(local_pack_ready or os_native_available),
        stt_configured=stt_configured,
        offline_mode=offline_mode,
        local_pack_ready=local_pack_ready,
        os_native_available=os_native_available,
        active_tier=active_tier,
        active_voice_quality=active_voice_quality,
        active_tts_label=active_tts_label,
        reusable_tts_providers=reusable_tts_providers,
        stt_tier=stt_tier,
        stt_is_local=stt_is_local,
        stt_provider_label=stt_provider_label,
    )


def _apply_quick_enable_sync(payload: QuickEnableVoiceRequest) -> QuickEnableVoiceResponse:
    common._require_settings_admin()
    from copy import deepcopy

    from deeptutor.services.config.model_catalog import get_model_catalog_service
    from deeptutor.services.config.provider_runtime import TTS_PROVIDERS

    catalog_service = get_model_catalog_service()
    current = catalog_service.load()
    proposed = deepcopy(current)
    services = proposed.setdefault("services", {})
    tts_bucket = services.setdefault(
        "tts",
        {"active_profile_id": None, "active_model_id": None, "profiles": []},
    )
    profiles = tts_bucket.setdefault("profiles", [])

    if payload.mode == "local_openai_tts":
        try:
            validated_url = validate_loopback_tts_url(payload.base_url or "http://127.0.0.1:8080/v1")
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        provider = "local_openai_tts"
        profile_id = "quick-local-openai-tts"
        model_id = "quick-local-model"
        chosen_model = (payload.model or "").strip() or "tts-1"
        chosen_voice = (payload.voice or "").strip()
        chosen_format = (payload.response_format or "").strip() or "mp3"
        profile_record = {
            "id": profile_id,
            "name": TTS_PROVIDERS[provider].label,
            "binding": provider,
            "base_url": validated_url,
            "api_key": "",
            "api_version": "",
            "extra_headers": {},
            "models": [
                {
                    "id": model_id,
                    "name": chosen_model,
                    "model": chosen_model,
                    "voice": chosen_voice,
                    "response_format": chosen_format,
                }
            ],
        }
    else:
        provider_canon = _canonical_reusable_tts_provider(payload.provider)
        if provider_canon is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Quick-enable key reuse supports SiliconFlow or DashScope.",
            )
        cred = _find_reusable_tts_credential(current, provider_canon)
        if cred is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"No saved {TTS_PROVIDERS[provider_canon].label} API key was found.",
            )
        api_key, source_url, _src_service, _src_label = cred
        provider = provider_canon
        spec = TTS_PROVIDERS[provider]
        default_model, default_voice = _REUSABLE_TTS_DEFAULTS[provider]
        requested_model = (payload.model or "").strip()
        if provider == "dashscope":
            # DashScopeTTSAdapter natively handles qwen3-tts-* and qwen-audio-*-tts-*.
            if not requested_model or requested_model.startswith("cosyvoice"):
                chosen_model = "qwen3-tts-flash"
            else:
                chosen_model = requested_model
            base_url = _dashscope_tts_base_url(source_url, spec.default_api_base)
            chosen_format = (payload.response_format or "").strip() or "wav"
            chosen_voice = (payload.voice or "").strip() or (
                default_voice if chosen_model.startswith("qwen3-tts-") else ""
            )
        else:
            chosen_model = requested_model or default_model
            base_url = spec.default_api_base
            chosen_format = (payload.response_format or "").strip() or "mp3"
            chosen_voice = (payload.voice or "").strip() or (
                default_voice if chosen_model == "FunAudioLLM/CosyVoice2-0.5B" else ""
            )

        profile_id = f"quick-{provider}"
        model_id = f"quick-{provider}-model"
        profile_record = {
            "id": profile_id,
            "name": f"{spec.label} (Quick Enable)",
            "binding": provider,
            "base_url": base_url,
            "api_key": api_key,
            "api_version": "",
            "extra_headers": {},
            "models": [
                {
                    "id": model_id,
                    "name": chosen_model,
                    "model": chosen_model,
                    "voice": chosen_voice,
                    "response_format": chosen_format,
                }
            ],
        }

    existing_idx = next(
        (i for i, item in enumerate(profiles) if isinstance(item, dict) and item.get("id") == profile_id),
        None,
    )
    if existing_idx is None:
        profiles.append(profile_record)
    else:
        profiles[existing_idx] = profile_record
    tts_bucket["active_profile_id"] = profile_id
    tts_bucket["active_model_id"] = model_id
    catalog_service.apply(proposed)
    applied_catalog = catalog_service.load()

    from deeptutor.services.config.settings_draft import (
        get_settings_draft_service,
        is_empty_draft,
    )
    from deeptutor.services.llm.config import clear_llm_config_cache
    from deeptutor.services.onboarding.readiness import invalidate_model_readiness

    draft_service = get_settings_draft_service()
    stored_draft = draft_service.load()
    if isinstance(stored_draft, dict) and isinstance(stored_draft.get("catalog"), dict):
        draft_catalog = stored_draft["catalog"]
        applied_tts = applied_catalog.get("services", {}).get("tts")
        if isinstance(applied_tts, dict):
            draft_catalog.setdefault("services", {})["tts"] = deepcopy(applied_tts)
        if draft_catalog == applied_catalog:
            stored_draft["catalog"] = None
        if is_empty_draft(stored_draft):
            draft_service.clear()
        else:
            draft_service.save(stored_draft)

    invalidate_model_readiness()
    clear_llm_config_cache()

    spec_out = TTS_PROVIDERS[provider]
    active_tier: Literal["cloud", "local_onnx", "local_openai", "os_native", "none"] = (
        "local_openai" if provider == "local_openai_tts" else "cloud"
    )
    return QuickEnableVoiceResponse(
        status="enabled",
        mode=payload.mode,
        provider=provider,
        profile_id=profile_id,
        model_id=model_id,
        model=chosen_model,
        active_tier=active_tier,
        active_voice_quality=_voice_quality_for_tier(active_tier),
        active_tts_label=f"{spec_out.label} ({chosen_model})",
    )


@router.post(
    "/quick-enable",
    dependencies=[Depends(require_admin)],
    response_model=QuickEnableVoiceResponse,
)
async def quick_enable_voice(payload: QuickEnableVoiceRequest) -> QuickEnableVoiceResponse:
    """Admin-only one-click activation of natural cloud TTS (reusing saved key) or local loopback TTS."""
    return await asyncio.to_thread(_apply_quick_enable_sync, payload)


@router.get("/local-packs", response_model=LocalVoicePacksListResponse)
def get_local_voice_packs() -> LocalVoicePacksListResponse:
    """List on-demand offline voice packs and their live installation/verification state."""
    from deeptutor.services.voice.probes import (
        is_local_onnx_runtime_available,
        is_os_native_tts_supported,
    )

    packs = [_to_pack_model(p) for p in list_local_voice_packs()]
    return LocalVoicePacksListResponse(
        packs=packs,
        onnx_runtime_available=is_local_onnx_runtime_available(),
        os_native_available=is_os_native_tts_supported(),
    )


@router.post("/local-packs/{pack_id}/install", response_model=LocalVoicePackItem)
async def install_local_voice_pack_endpoint(pack_id: str) -> LocalVoicePackItem:
    """Start on-demand download + SHA-256 verification for a local offline voice pack."""
    try:
        state = await start_local_voice_pack_install(pack_id)
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="install_failed") from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _to_pack_model(state)


@router.post("/local-packs/{pack_id}/cancel", response_model=LocalVoicePackItem)
async def cancel_local_voice_pack_endpoint(pack_id: str) -> LocalVoicePackItem:
    """Cancel an in-progress local offline voice pack download."""
    try:
        state = await cancel_local_voice_pack_install(pack_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _to_pack_model(state)


@router.delete("/local-packs/{pack_id}", response_model=LocalVoicePackItem)
async def delete_local_voice_pack_endpoint(pack_id: str) -> LocalVoicePackItem:
    """Unload active ONNX runtime and uninstall a local offline voice pack from disk."""
    try:
        state = await uninstall_local_voice_pack(pack_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _to_pack_model(state)


class TTSRequest(BaseModel):
    """Text-to-speech request body."""

    text: str = Field(..., min_length=1, max_length=16_000)
    voice: str | None = None
    format: str | None = None
    language: str | None = None


@router.post("/tts", response_class=WireResponse, responses=media_response("audio/*"))
async def text_to_speech(payload: TTSRequest) -> Response:
    """Synthesize ``text`` to audio using the active TTS provider."""
    tts_tier = await asyncio.to_thread(_resolve_tts_tier, payload.text)
    try:
        if not _active_tts_is_local(payload.text):
            await asyncio.to_thread(_reserve_learner_voice_call)
        audio, content_type = await synthesize_speech(
            payload.text,
            voice=payload.voice,
            response_format=payload.format,
            language=payload.language,
        )
    except ValueError as exc:  # missing/invalid configuration
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except VoiceProviderTimeout as exc:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=str(exc)) from exc
    except VoiceProviderError as exc:
        logger.warning("TTS provider error: %s", exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    pcm_info = _parse_pcm_content_type(content_type)
    if pcm_info:
        sample_rate, channels = pcm_info
        audio = _pcm16_to_wav(audio, sample_rate=sample_rate, channels=channels)
        content_type = "audio/wav"
    return Response(
        content=audio,
        media_type=content_type,
        headers={
            "Cache-Control": "no-store",
            "X-Lucern-TTS-Tier": tts_tier,
        },
    )


def _resolve_tts_provider_name(text_hint: str = "") -> str:
    try:
        from deeptutor.services.config.provider_runtime import resolve_tts_runtime_config

        cfg = resolve_tts_runtime_config(allow_offline_fallback=True, text_hint=text_hint)
        provider_name = str(getattr(cfg, "provider_name", "") or "").strip()
        if provider_name:
            return provider_name
    except Exception:
        pass
    return _resolve_tts_tier(text_hint)


class CueTTSRequest(BaseModel):
    """Single-cue low-latency TTS request body."""

    model_config = ConfigDict(extra="forbid")

    cue_id: str = Field(..., min_length=1, max_length=128)
    text: str = Field(..., min_length=1, max_length=4_000)
    language: str | None = None
    pace_mode: Literal["fast_45s", "standard", "socratic"] = "standard"
    voice: str | None = None
    format: str | None = None
    block_id: str | None = None


class CueTimelineItemInput(BaseModel):
    """One semantic narration cue submitted for measured timeline reconciliation."""

    model_config = ConfigDict(extra="forbid")

    cue_id: str = Field(..., min_length=1, max_length=128)
    block_id: str = Field(default="", max_length=128)
    text: str = Field(..., min_length=1, max_length=4_000)
    start_ms: int = Field(default=0, ge=0)
    end_ms: int = Field(default=0, ge=0)
    measured_duration_ms: int | None = Field(default=None, ge=0)


class CueTimelineRequest(BaseModel):
    """Batch cue timeline measurement & reconciliation request body."""

    model_config = ConfigDict(extra="forbid")

    cues: list[CueTimelineItemInput] = Field(..., min_length=1, max_length=64)
    language: str | None = None
    pace_mode: Literal["fast_45s", "standard", "socratic"] = "standard"
    voice: str | None = None
    format: str | None = None
    synthesize_missing: bool = True
    include_audio_base64: bool = False
    data_saver_mode: bool = False
    max_concurrency: int = Field(default=3, ge=1, le=6)


class ReconciledCueTimelineItem(BaseModel):
    """Reconciled cue timing entry returned by ``POST /tts/cues/timeline``."""

    model_config = ConfigDict(extra="forbid")

    cue_id: str
    block_id: str
    text: str
    estimated_start_ms: int
    estimated_end_ms: int
    actual_start_ms: int
    actual_end_ms: int
    actual_duration_ms: int
    pause_after_ms: int
    measured: bool
    duration_source: str
    provider: str | None = None
    audio_base64: str | None = None
    content_type: str | None = None
    degraded: bool = False
    error_code: str | None = None


class CueTimelineResponse(BaseModel):
    """Measured cue timeline response with residual drift diagnostics."""

    model_config = ConfigDict(extra="forbid")

    pace_mode: Literal["fast_45s", "standard", "socratic"]
    total_duration_ms: int
    max_drift_ms: float
    pre_reconcile_drift_ms: float
    degraded: bool = False
    degraded_reason: str | None = None
    tts_tier: str
    cues: list[ReconciledCueTimelineItem]


@router.post("/tts/cue", response_class=WireResponse, responses=media_response("audio/*"))
async def text_to_speech_cue(payload: CueTTSRequest) -> Response:
    """Synthesize a single narration cue and return measured millisecond duration headers."""
    from deeptutor.services.voice.cue_timeline import (
        sanitize_header_value,
        synthesize_cue_audio,
    )

    clean_cue_id = sanitize_header_value(payload.cue_id)
    if not clean_cue_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="cue_id must not be empty."
        )
    clean_text = str(payload.text or "").strip()
    if not clean_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Cue text must not be empty."
        )

    tts_tier = await asyncio.to_thread(_resolve_tts_tier, clean_text)
    try:
        if not await asyncio.to_thread(_active_tts_is_local, clean_text):
            await asyncio.to_thread(_reserve_learner_voice_call)
        result = await synthesize_cue_audio(
            clean_cue_id,
            clean_text,
            language=payload.language,
            pace_mode=payload.pace_mode,
            voice=payload.voice,
            response_format=payload.format,
            include_base64=False,
            synthesizer=synthesize_speech,
            provider_resolver=_resolve_tts_provider_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except VoiceProviderTimeout as exc:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=str(exc)) from exc
    except VoiceProviderHTTPError as exc:
        if exc.status_code == status.HTTP_429_TOO_MANY_REQUESTS:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)
            ) from exc
        logger.warning("Cue TTS provider HTTP error: %s", exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except VoiceProviderError as exc:
        logger.warning("Cue TTS provider error: %s", exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    return Response(
        content=result.audio_bytes,
        media_type=result.content_type,
        headers={
            "Cache-Control": "no-store",
            "X-Lucern-Cue-Id": sanitize_header_value(result.cue_id),
            "X-Lucern-Cue-Duration-Ms": str(result.actual_duration_ms),
            "X-Lucern-Duration-Source": result.duration_source,
            "X-Lucern-Provider": sanitize_header_value(result.provider or tts_tier),
            "X-Lucern-TTS-Tier": tts_tier,
            "X-Lucern-Pace-Mode": result.pace_mode,
            "Access-Control-Expose-Headers": (
                "X-Lucern-Cue-Duration-Ms, X-Lucern-Cue-Id, X-Lucern-Provider, "
                "X-Lucern-TTS-Tier, X-Lucern-Pace-Mode, X-Lucern-Duration-Source"
            ),
        },
    )


@router.post("/tts/cues/timeline", response_model=CueTimelineResponse)
async def text_to_speech_cues_timeline(payload: CueTimelineRequest) -> CueTimelineResponse:
    """Measure/verify multi-cue audio durations (Cue-0 prioritized) and reconcile exact intervals."""
    from deeptutor.services.voice.cue_timeline import synthesize_cue_timeline

    tts_tier = await asyncio.to_thread(_resolve_tts_tier, payload.cues[0].text)

    async def _quota_guard(cue_text: str) -> None:
        if not await asyncio.to_thread(_active_tts_is_local, cue_text):
            await asyncio.to_thread(_reserve_learner_voice_call)

    batch = await synthesize_cue_timeline(
        payload.cues,
        language=payload.language,
        pace_mode=payload.pace_mode,
        voice=payload.voice,
        response_format=payload.format,
        synthesize_missing=payload.synthesize_missing,
        include_audio_base64=payload.include_audio_base64,
        data_saver_mode=payload.data_saver_mode,
        max_concurrency=payload.max_concurrency,
        synthesizer=synthesize_speech,
        quota_guard=_quota_guard,
        provider_resolver=_resolve_tts_provider_name,
    )
    return CueTimelineResponse(
        pace_mode=batch.pace_mode,
        total_duration_ms=batch.total_duration_ms,
        max_drift_ms=batch.max_drift_ms,
        pre_reconcile_drift_ms=batch.pre_reconcile_drift_ms,
        degraded=batch.degraded,
        degraded_reason=batch.degraded_reason,
        tts_tier=tts_tier,
        cues=[
            ReconciledCueTimelineItem(
                cue_id=item.timing.cue_id,
                block_id=item.timing.block_id,
                text=item.timing.text,
                estimated_start_ms=item.timing.estimated_start_ms,
                estimated_end_ms=item.timing.estimated_end_ms,
                actual_start_ms=item.timing.actual_start_ms,
                actual_end_ms=item.timing.actual_end_ms,
                actual_duration_ms=item.timing.actual_duration_ms,
                pause_after_ms=item.timing.pause_after_ms,
                measured=item.timing.measured,
                duration_source=item.duration_source,
                provider=item.provider,
                audio_base64=item.audio_base64,
                content_type=item.content_type,
                degraded=item.degraded,
                error_code=item.error_code,
            )
            for item in batch.items
        ],
    )


@router.post("/stt")
async def speech_to_text(
    file: UploadFile = File(...),
    language: str | None = Form(default=None),
    include_cues: bool = Form(default=False),
) -> dict[str, Any]:
    """Transcribe an uploaded audio clip using the active STT provider."""
    from deeptutor.services.voice import transcribe_audio_cues

    audio = await file.read(_MAX_AUDIO_BYTES + 1)
    if not audio:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty audio upload.")
    if len(audio) > _MAX_AUDIO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Audio exceeds the 25 MB limit.",
        )
    try:
        if not await asyncio.to_thread(_active_stt_is_local):
            await asyncio.to_thread(_reserve_learner_voice_call)
        if include_cues is True:
            raw_cues = await transcribe_audio_cues(
                audio,
                filename=file.filename or "audio.webm",
                content_type=file.content_type or "application/octet-stream",
                language=language,
            )
            cues = [
                {
                    "start": float(getattr(c, "start_seconds", 0.0) or 0.0),
                    "end": float(getattr(c, "end_seconds", 0.0) or 0.0)
                    if getattr(c, "end_seconds", None) is not None
                    else None,
                    "text": str(getattr(c, "text", "") or "").strip(),
                }
                for c in (raw_cues or [])
                if str(getattr(c, "text", "") or "").strip()
            ]
            return {"text": " ".join(c["text"] for c in cues).strip(), "cues": cues}
        text = await transcribe_audio(
            audio,
            filename=file.filename or "audio.webm",
            content_type=file.content_type or "application/octet-stream",
            language=language,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except VoiceProviderTimeout as exc:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=str(exc)) from exc
    except VoiceProviderError as exc:
        logger.warning("STT provider error: %s", exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return {"text": text}


class StructureQuestionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    transcript: str = Field(min_length=4, max_length=4_000)
    language: Literal["zh", "en"] = "zh"
    context_excerpt: str = Field(default="", max_length=1_200)


class StructureQuestionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    known: str = Field(max_length=600)
    stuck_point: str = Field(max_length=600)
    goal: str = Field(max_length=600)
    formatted_prompt: str = Field(max_length=2_000)
    used_llm: bool = True


_KNOWN_CUE_RE = re.compile(
    r"(?:已知|我(?:已经|刚|大概)?(?:知道|了解|理解|学过|看了|算出|推导)|前面|本来|条件是|"
    r"\bi\s+(?:already\s+)?(?:know|understand|read|tried|got|found)\b|\bgiven\b|\bassuming\b|\bso far\b)",
    re.IGNORECASE,
)
_STUCK_CUE_RE = re.compile(
    r"(?:但是|不过|可是|然而|卡在|卡住|不懂|不明白|搞不清|困惑|为什么|为啥|怎么会|报错|不对|没看懂|混淆|矛盾|"
    r"\bbut\b|\bhowever\b|\bstuck\b|\bconfused\b|\bdon'?t understand\b|\bdo not understand\b|"
    r"\bunclear\b|\bwhy\b|\bhow come\b|\berror\b|\bfails?\b|\bcan'?t figure\b)",
    re.IGNORECASE,
)
_GOAL_CUE_RE = re.compile(
    r"(?:我想|想要|希望|请问|能不能|帮我|怎么|如何|是不是|目标|需要|下一步|应该|"
    r"\bi want\b|\bi'?d like\b|\bcould you\b|\bcan you\b|\bhelp me\b|\bhow (?:do|to)\b|\bshould i\b|\bgoal\b)",
    re.IGNORECASE,
)


def _format_structured_prompt(
    known: str,
    stuck_point: str,
    goal: str,
    language: Literal["zh", "en"],
) -> str:
    if language == "en":
        text = f"Known: {known}\nStuck point: {stuck_point}\nGoal: {goal}"
    else:
        text = f"【已知】{known}\n【卡点】{stuck_point}\n【目标】{goal}"
    return text[:2_000]


def _heuristic_structure_question(
    transcript: str,
    language: Literal["zh", "en"] = "zh",
    context_excerpt: str = "",
) -> StructureQuestionResponse:
    """Deterministic 0-token fallback splitter for dictated learning questions."""
    cleaned = re.sub(r"\s+", " ", transcript).strip()
    clauses = [c.strip(" ，,;；") for c in re.split(r"[。！？.!?\n；;]+", cleaned) if c.strip(" ，,;；")]
    if len(clauses) <= 1:
        subclauses = [c.strip() for c in re.split(r"[，,]+", cleaned) if c.strip()]
        if len(subclauses) >= 2:
            clauses = subclauses

    known_parts: list[str] = []
    stuck_parts: list[str] = []
    goal_parts: list[str] = []
    unassigned: list[str] = []

    for clause in clauses:
        has_known = bool(_KNOWN_CUE_RE.search(clause))
        has_stuck = bool(_STUCK_CUE_RE.search(clause))
        has_goal = bool(_GOAL_CUE_RE.search(clause))
        if has_stuck:
            stuck_parts.append(clause)
        elif has_goal and not has_known:
            goal_parts.append(clause)
        elif has_known:
            known_parts.append(clause)
        else:
            unassigned.append(clause)

    for clause in unassigned:
        if not known_parts and (len(clauses) >= 3 or stuck_parts or goal_parts):
            known_parts.append(clause)
        elif not stuck_parts:
            stuck_parts.append(clause)
        elif not goal_parts:
            goal_parts.append(clause)
        else:
            stuck_parts.append(clause)

    if not known_parts:
        if context_excerpt.strip():
            excerpt_snippet = re.sub(r"\s+", " ", context_excerpt).strip()[:160]
            known = (
                f"Context: {excerpt_snippet}"
                if language == "en"
                else f"当前片段背景：{excerpt_snippet}"
            )
        else:
            known = (
                "Background context stated in my question."
                if language == "en"
                else "已结合当前学习主题提出问题"
            )
    else:
        joiner = "; " if language == "en" else "；"
        known = joiner.join(known_parts)

    if not stuck_parts:
        stuck_point = cleaned
    else:
        joiner = "; " if language == "en" else "；"
        stuck_point = joiner.join(stuck_parts)

    if not goal_parts:
        goal = (
            "Clarify the core confusion and explain the next step."
            if language == "en"
            else "理清上述关键卡点并确认下一步思路"
        )
    else:
        joiner = "; " if language == "en" else "；"
        goal = joiner.join(goal_parts)

    known = known.strip()[:600]
    stuck_point = stuck_point.strip()[:600]
    goal = goal.strip()[:600]
    formatted = _format_structured_prompt(known, stuck_point, goal, language)
    return StructureQuestionResponse(
        known=known,
        stuck_point=stuck_point,
        goal=goal,
        formatted_prompt=formatted,
        used_llm=False,
    )


def _parse_structured_question_json(
    raw: str,
    language: Literal["zh", "en"],
) -> StructureQuestionResponse | None:
    text = (raw or "").strip()
    if not text:
        return None
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    from deeptutor.utils.latex.json_escape import sanitize_latex_json_escapes

    try:
        parsed = json.loads(sanitize_latex_json_escapes(match.group(0)))
    except (ValueError, TypeError):
        return None
    if not isinstance(parsed, dict):
        return None
    known = str(parsed.get("known") or "").strip()[:600]
    stuck_point = str(parsed.get("stuck_point") or "").strip()[:600]
    goal = str(parsed.get("goal") or "").strip()[:600]
    if not (known and stuck_point and goal):
        return None
    formatted = str(parsed.get("formatted_prompt") or "").strip()[:2_000]
    if not formatted:
        formatted = _format_structured_prompt(known, stuck_point, goal, language)
    return StructureQuestionResponse(
        known=known,
        stuck_point=stuck_point,
        goal=goal,
        formatted_prompt=formatted,
        used_llm=True,
    )


async def _complete_structure_question(prompt: str, system_prompt: str) -> str:
    from deeptutor.services.llm import complete
    from deeptutor.services.model_selection.tasks import TaskKind, task_llm_scope
    from deeptutor.services.onboarding.readiness import is_llm_configured

    if not await asyncio.to_thread(is_llm_configured):
        raise RuntimeError("No active LLM is configured.")

    with task_llm_scope(TaskKind.CHAT_ASK_HINT):
        return await complete(
            prompt=prompt,
            system_prompt=system_prompt,
            max_retries=0,
        )


@router.post("/structure-question", response_model=StructureQuestionResponse)
async def structure_voice_question(
    payload: StructureQuestionRequest,
) -> StructureQuestionResponse:
    """Organize a raw voice transcript into {known, stuck_point, goal} with 4s LLM timeout + 0-token fallback."""
    from deeptutor.services.config.provider_runtime import _is_offline_mode_enabled

    if _is_offline_mode_enabled():
        return _heuristic_structure_question(
            payload.transcript,
            language=payload.language,
            context_excerpt=payload.context_excerpt,
        )

    lang_hint = "English" if payload.language == "en" else "Simplified Chinese"
    system_prompt = (
        f"You organize a learner's spoken question into 3 concise elements in {lang_hint}. "
        'Return ONLY valid JSON with keys: "known", "stuck_point", "goal". '
        "Preserve mathematical notation and exact terms; do not invent facts."
    )
    user_parts = [f"Transcript:\n{payload.transcript}"]
    if payload.context_excerpt:
        user_parts.append(f"Context excerpt:\n{payload.context_excerpt}")
    user_prompt = "\n\n".join(user_parts)

    try:
        raw = await asyncio.wait_for(
            _complete_structure_question(user_prompt, system_prompt),
            timeout=_STRUCTURE_LLM_TIMEOUT_SECONDS,
        )
        structured = _parse_structured_question_json(raw, payload.language)
        if structured is not None:
            return structured
    except Exception:
        logger.debug("Voice question structuring fell back to 0-token heuristic", exc_info=True)

    return _heuristic_structure_question(
        payload.transcript,
        language=payload.language,
        context_excerpt=payload.context_excerpt,
    )
