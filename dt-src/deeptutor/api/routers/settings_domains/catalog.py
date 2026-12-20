"""Model catalog, provider configuration and selection."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
import contextlib
from copy import deepcopy
import json
import re
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from deeptutor.api.contracts.model_options import LLMOptionsResponse
from deeptutor.api.contracts.responses import settings as settings_responses
from deeptutor.api.routers.auth import require_admin
from deeptutor.multi_user.model_access import allowed_llm_options
from deeptutor.services.config import (
    CATALOG_SECRET_MASK,
    redact_catalog_secrets,
    restore_catalog_secrets,
)
from deeptutor.services.config.model_catalog import (
    CatalogCredentialOriginError,
    effective_provider_origin_url,
    require_credential_origin,
)
from deeptutor.services.config.settings_draft import (
    is_empty_draft,
    merge_draft_secrets,
    redact_draft,
)
from deeptutor.services.model_selection import list_llm_options

from . import common
from .common import (
    CatalogPayload,
    logger,
)

router = APIRouter()


class ProviderEditPayload(BaseModel):
    service: Literal["llm", "task", "embedding", "search", "tts", "stt", "imagegen", "videogen"]
    profile: dict[str, Any]
    connection: dict[str, Any] | None = None
    active_model_id: str | None = None
    activate: bool = False


class RegistryEditPayload(BaseModel):
    kind: Literal["provider", "model", "default", "task_choice"]
    task: dict[str, Any] | None = None
    ref: dict[str, Any] | None = None
    fields: dict[str, Any] | None = None
    service: (
        Literal["llm", "task", "embedding", "search", "tts", "stt", "imagegen", "videogen"] | None
    ) = None
    profile_id: str | None = None
    model_id: str | None = None
    model: dict[str, Any] | None = None
    config: dict[str, Any] | None = None
    delete: bool = False


class CatalogServicePayload(BaseModel):
    """One model-catalog service to promote without touching other drafts."""

    service: Literal[
        "llm",
        "task",
        "embedding",
        "search",
        "tts",
        "stt",
        "imagegen",
        "videogen",
    ]
    config: dict[str, Any]


class FetchModelsPayload(BaseModel):
    llm_network: dict[str, str] | None = None
    binding: str = ""
    base_url: str | None = ""
    api_key: Optional[str] = None
    profile_id: Optional[str] = None
    connection_id: Optional[str] = None
    # Which LLM-shaped service the profile lives in (for resolving a masked key).
    service: Literal["llm", "task"] = "llm"
    # The profile's API format; decides whether /models takes Anthropic headers.
    api_format: Optional[str] = None


class ModelCapabilitiesQuery(BaseModel):
    binding: str = ""
    model: str = ""


class ProviderProbePayload(BaseModel):
    llm_network: dict[str, str] | None = None
    binding: str = "openai"
    base_url: str | None = ""
    api_key: str | list[str] | None = None
    api_format: str | None = "auto"
    api_version: str | None = ""
    extra_headers: dict[str, str] | str | None = None
    proxy: str | None = ""
    service: Literal["llm", "task", "embedding", "search", "tts", "stt", "imagegen", "videogen"] = (
        "llm"
    )
    profile_id: str | None = None
    connection_id: str | None = None


@contextlib.contextmanager
def _runtime_catalog_write() -> Iterator[None]:
    """Bracket a write to the model catalog, resetting clients if it landed.

    The LLM and embedding clients are process-wide singletons that resolve
    from this one file, so resetting them affects any user turn mid-flight on
    another worker; admins issuing Apply during active sessions accept that,
    and the WARNING keeps the cause in the audit trail.

    An apply that saved the catalog already on disk changes nothing those
    clients would read. That is the shape a settings visit re-applying the
    same configuration takes, and each redundant reset flipped the backend
    client out from under an in-flight turn and dropped it into the provider
    retry ladder — the cold start whose first message sat in a loop until a
    restart (#1421).

    Whether the catalog changed is a property of the file, not of the caller,
    so both sides are read here. Five endpoints each assembling their own
    before/after pair is five chances to pair the wrong two and a sixth
    endpoint's chance to forget; wrapping the write is the whole contract.

    A write that raises leaves the block without resetting, which is what a
    failed write should do: there is nothing new for the clients to read.
    """
    service = common.get_model_catalog_service()
    before = service.load()
    from deeptutor.services.model_network import ModelNetworkError

    try:
        yield
    except ModelNetworkError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except PermissionError as exc:
        # #1984: filesystem denial is not an authentication failure. Preserve
        # the atomic writer's failure boundary and the unapplied draft; do not
        # blindly retry a stale catalog over another writer's newer settings.
        logger.exception("Filesystem access denied while saving the model catalog")
        raise HTTPException(
            status_code=503,
            detail=(
                "The server could not save model settings because filesystem access was denied. "
                "Check the server service account's permissions on the settings folder and "
                "whether another process or security software is holding model_catalog.json, "
                "then retry."
            ),
        ) from exc
    if service.load() == before:
        return
    logger.warning(
        "Admin applied catalog; resetting global LLM/embedding clients. "
        "In-flight user turns may flip backend client mid-call."
    )
    from deeptutor.services.embedding.client import reset_embedding_client
    from deeptutor.services.llm.client import reset_llm_client
    from deeptutor.services.llm.config import clear_llm_config_cache
    from deeptutor.services.onboarding.readiness import invalidate_model_readiness

    invalidate_model_readiness()
    clear_llm_config_cache()
    reset_llm_client()
    reset_embedding_client()


@router.get("/catalog", dependencies=[Depends(require_admin)])
def get_catalog():
    common._require_settings_admin()
    return {"catalog": redact_catalog_secrets(common.get_model_catalog_service().load())}


@router.get("/llm-options", response_model=LLMOptionsResponse, response_model_exclude_unset=True)
async def get_llm_options():
    def _get_sync():
        if not common.get_current_user().is_admin:
            return allowed_llm_options()
        return list_llm_options(common.get_model_catalog_service().load())

    return await asyncio.to_thread(_get_sync)


@router.put(
    "/catalog",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.UpdateCatalogResponse,
    response_model_exclude_unset=True,
)
async def update_catalog(payload: CatalogPayload):
    def _update_sync():
        common._require_settings_admin()
        service = common.get_model_catalog_service()
        current = service.load()
        restored = restore_catalog_secrets(payload.catalog, current)
        proposed = restored
        with _runtime_catalog_write():
            catalog = service.save(proposed)
        return {"catalog": redact_catalog_secrets(catalog)}

    return await asyncio.to_thread(_update_sync)


@router.post(
    "/apply/registry",
    dependencies=[Depends(require_admin), Depends(common.private_draft_response)],
    response_model=settings_responses.ApplyRegistryEditResponse,
    response_model_exclude_unset=True,
)
async def apply_registry_edit(payload: RegistryEditPayload):
    """Promote one provider, model, or default without replacing other drafts."""
    from deeptutor.services.settings.registry_edit import merge_registry_edit

    def _apply_sync():
        common._require_settings_admin()
        service = common.get_model_catalog_service()
        draft_service = common.get_settings_draft_service()
        stored = draft_service.load()
        current = service.load()
        edit = payload.model_dump(exclude_none=True)
        try:
            proposed = merge_registry_edit(current, edit, stored_draft=stored.get("catalog"))
            draft_catalog = stored.get("catalog")
            if isinstance(draft_catalog, dict):
                stored["catalog"] = merge_registry_edit(draft_catalog, edit, stored_draft=proposed)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        with _runtime_catalog_write():
            service.apply(proposed)
        catalog = service.load()
        if stored.get("catalog") == catalog:
            stored["catalog"] = None
        if is_empty_draft(stored):
            draft_service.clear()
            public_draft = None
        else:
            public_draft = redact_draft(draft_service.save(stored))
        return {"catalog": redact_catalog_secrets(catalog), "draft": public_draft}

    return await asyncio.to_thread(_apply_sync)


@router.post("/apply/provider", dependencies=[Depends(require_admin), Depends(common.private_draft_response)])
async def apply_provider_edit(payload: ProviderEditPayload):
    """Save the provider on screen, preserving every unrelated live/draft entry."""
    from deeptutor.services.settings.provider_edit import merge_provider_edit

    def _apply_sync():
        common._require_settings_admin()
        service = common.get_model_catalog_service()
        draft_service = common.get_settings_draft_service()
        stored = draft_service.load()
        current = service.load()
        try:
            proposed = merge_provider_edit(
                current,
                payload.service,
                payload.profile,
                connection=payload.connection,
                active_model_id=payload.active_model_id,
                activate=payload.activate,
                stored_draft=stored.get("catalog"),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        reconciled = proposed
        with _runtime_catalog_write():
            service.apply(reconciled)
        catalog = service.load()
        draft_catalog = stored.get("catalog")
        if isinstance(draft_catalog, dict):
            # Advance only the addressed profile in a saved draft, preserving edits
            # to its sibling providers and to all non-model settings.
            saved_profile = next(
                item
                for item in catalog["services"][payload.service]["profiles"]
                if item["id"] == payload.profile["id"]
            )
            saved_connection = next(
                (
                    item
                    for item in catalog.get("connections", [])
                    if item["id"] == (payload.connection or {}).get("id")
                ),
                None,
            )
            stored["catalog"] = merge_provider_edit(
                draft_catalog,
                payload.service,
                saved_profile,
                connection=saved_connection,
                activate=payload.activate,
                active_model_id=payload.active_model_id,
            )
            if stored["catalog"] == catalog:
                stored["catalog"] = None
        if is_empty_draft(stored):
            draft_service.clear()
            public_draft = None
        else:
            public_draft = redact_draft(draft_service.save(stored))
        return {"catalog": redact_catalog_secrets(catalog), "draft": public_draft}

    return await asyncio.to_thread(_apply_sync)


@router.post(
    "/apply/service",
    dependencies=[Depends(require_admin), Depends(common.private_draft_response)],
    response_model=settings_responses.ApplyCatalogServiceResponse,
    response_model_exclude_unset=True,
)
async def apply_catalog_service(payload: CatalogServicePayload):
    """Apply one model service while leaving every other draft untouched.

    Provider dialogs use this narrower commit path for their Done action. A
    user may still have unrelated edits elsewhere in Settings, and closing an
    STT dialog must not silently promote those edits too.
    """

    def _apply_sync():
        common._require_settings_admin()
        service = common.get_model_catalog_service()
        current = service.load()
        draft_service = common.get_settings_draft_service()
        stored_draft = draft_service.load()
        proposed = deepcopy(current)
        proposed.setdefault("services", {})[payload.service] = deepcopy(payload.config)
        saved_catalog = stored_draft.get("catalog")
        restored = (
            restore_catalog_secrets(proposed, saved_catalog, preserve_empty_mask=True)
            if isinstance(saved_catalog, dict)
            else proposed
        )
        restored = restore_catalog_secrets(restored, current)
        if payload.service == "task" and payload.config.get("mode") == "reference":
            from deeptutor.services.model_selection import apply_llm_selection_to_catalog

            try:
                selection = payload.config.get("selection")
                if not selection or not selection.get("profile_id") or not selection.get("model_id"):
                    raise ValueError("Choose a configured task model first.")
                apply_llm_selection_to_catalog(restored, selection)
            except (ValueError, AttributeError) as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        reconciled = restored
        with _runtime_catalog_write():
            runtime = service.apply(reconciled)
        catalog = service.load()

        # A previously saved draft contains a full catalog. Keep it, but advance
        # this one service to the value that is now live; otherwise reloading the
        # page would resurrect the pre-apply STT configuration over the live one.
        draft_catalog = stored_draft.get("catalog")
        if isinstance(draft_catalog, dict):
            draft_catalog.setdefault("services", {})[payload.service] = deepcopy(
                catalog["services"][payload.service]
            )
            stored_draft["catalog"] = None if draft_catalog == catalog else draft_catalog

        if is_empty_draft(stored_draft):
            draft_service.clear()
            public_draft = None
        else:
            public_draft = redact_draft(draft_service.save(stored_draft))

        return {
            "message": f"{payload.service} settings applied to runtime.",
            "catalog": redact_catalog_secrets(catalog),
            "draft": public_draft,
            "runtime": runtime,
        }

    return await asyncio.to_thread(_apply_sync)


@router.post(
    "/apply",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.ApplyCatalogResponse,
    response_model_exclude_unset=True,
)
async def apply_catalog(payload: CatalogPayload | None = None):
    """Move settings into the files the runtime reads, and clear the draft.

    With no body this promotes the stored draft's catalog, which is how the
    settings UI applies: credentials that only ever existed in a draft would
    otherwise have to round-trip through the browser as placeholders and come
    back resolving to the previous key.
    """
    def _apply_sync():
        common._require_settings_admin()
        service = common.get_model_catalog_service()
        draft_service = common.get_settings_draft_service()
        current = service.load()
        if payload is not None:
            proposed = merge_draft_secrets({"catalog": payload.catalog}, draft_service.load(), current)[
                "catalog"
            ]
        else:
            draft_catalog = draft_service.load().get("catalog")
            proposed = (
                restore_catalog_secrets(draft_catalog, current)
                if isinstance(draft_catalog, dict)
                else current
            )
        catalog = proposed
        with _runtime_catalog_write():
            applied = service.apply(catalog)
        catalog_after = service.load()
        draft_service.clear()
        return {
            "message": "Catalog applied to runtime settings.",
            "catalog": redact_catalog_secrets(catalog_after),
            "runtime": applied,
        }

    return await asyncio.to_thread(_apply_sync)


def _restore_probe_secrets(
    proposed: dict, saved: dict, *, preserve_empty_mask: bool = False
) -> dict:
    try:
        return restore_catalog_secrets(
            proposed, saved, preserve_empty_mask=preserve_empty_mask
        )
    except CatalogCredentialOriginError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post(
    "/test-provider",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.TestProviderConnectionResponse,
    response_model_exclude_unset=True,
)
async def test_provider_connection(payload: ProviderProbePayload):
    """Test current form credentials, resolving masks from draft/live settings by ID."""
    common._require_settings_admin()
    from deeptutor.services.model_network import ModelNetworkError, validate_model_network_backend

    api_format = (payload.api_format or "auto").strip() or "auto"
    base_url = (payload.base_url or "").strip()
    api_version = (payload.api_version or "").strip()
    proxy = (payload.proxy or "").strip()

    try:
        validate_model_network_backend(payload.binding, api_format, payload.llm_network)
    except ModelNetworkError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    from deeptutor.services.settings.provider_probe import probe_provider, probe_search_provider

    current = common.get_model_catalog_service().load()
    saved = common.get_settings_draft_service().load().get("catalog")
    probe_network = payload.llm_network
    if probe_network is None and (payload.connection_id or payload.profile_id):
        from deeptutor.services.config.provider_links import (
            provider_source,
            resolve_profile_provider,
        )

        ref = (
            {"connection_id": payload.connection_id}
            if payload.connection_id
            else {"service": payload.service, "profile_id": payload.profile_id}
        )
        for candidate in (saved, current):
            if not isinstance(candidate, dict):
                continue
            try:
                configured, _ = provider_source(candidate, ref)
                configured = resolve_profile_provider(candidate, payload.service, configured)
                if configured.get("llm_network") is not None:
                    probe_network = configured.get("llm_network")
                    break
            except ValueError:
                continue
    try:
        validate_model_network_backend(payload.binding, api_format, probe_network)
    except ModelNetworkError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    raw_headers = payload.extra_headers
    if isinstance(raw_headers, str):
        if not raw_headers.strip():
            parsed_headers: Any = {}
        else:
            try:
                parsed_headers = json.loads(raw_headers)
            except (ValueError, TypeError) as exc:
                raise HTTPException(status_code=400, detail="Invalid extra headers JSON.") from exc
    else:
        parsed_headers = raw_headers or {}
    if not isinstance(parsed_headers, dict) or any(
        not isinstance(v, str) for v in parsed_headers.values()
    ):
        raise HTTPException(status_code=400, detail="Extra headers must contain text values.")

    fields = payload.model_dump()
    fields["base_url"] = base_url
    fields["api_format"] = api_format
    fields["api_version"] = api_version
    fields["proxy"] = proxy
    fields["extra_headers"] = parsed_headers
    if payload.connection_id:
        fields["id"] = payload.connection_id
        fields["provider"] = payload.binding
        fields["source_service"] = payload.service
        proposed: dict[str, Any] = {"connections": [fields]}
    else:
        fields["id"] = payload.profile_id
        if payload.service == "search":
            fields["provider"] = payload.binding
        proposed = {"services": {payload.service: {"profiles": [fields]}}}

    if isinstance(saved, dict):
        proposed = _restore_probe_secrets(proposed, saved, preserve_empty_mask=True)
    proposed = _restore_probe_secrets(proposed, current)
    resolved = (
        proposed["connections"][0]
        if payload.connection_id
        else proposed["services"][payload.service]["profiles"][0]
    )
    from deeptutor.services.keypool import primary_api_key

    key = primary_api_key(resolved.get("api_key"))
    headers = resolved.get("extra_headers") or {}
    if not isinstance(headers, dict) or any(not isinstance(v, str) for v in headers.values()):
        raise HTTPException(status_code=400, detail="Extra headers must contain text values.")
    masked_key_requested = payload.api_key == CATALOG_SECRET_MASK or (
        isinstance(payload.api_key, list) and CATALOG_SECRET_MASK in payload.api_key
    )
    if (
        (masked_key_requested and not key)
        or key == CATALOG_SECRET_MASK
        or any(v == CATALOG_SECRET_MASK for v in headers.values())
    ):
        raise HTTPException(
            status_code=400, detail="Saved credentials were not found. Enter the key again."
        )
    if payload.service == "search":
        return await probe_search_provider(payload.binding, base_url, key, proxy=proxy)
    probe_url = base_url or effective_provider_origin_url(resolved, payload.service)
    from deeptutor.services.network_gateway_store import GatewayError, gateway_error_message

    try:
        return await probe_provider(
            payload.binding,
            probe_url,
            key,
            api_format,
            headers,
            api_version,
            llm_network=probe_network,
        )
    except GatewayError as exc:
        raise HTTPException(status_code=400, detail=gateway_error_message(exc)) from None


@router.post(
    "/fetch-models",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.FetchModelsFromProviderResponse,
    response_model_exclude_unset=True,
)
async def fetch_models_from_provider(payload: FetchModelsPayload):
    """List selectable model IDs using the provider's own authentication.

    Thin HTTP surface over ``factory.fetch_models`` so the settings UI can
    populate a model picker. Copilot uses the caller's owner-private CLI login,
    not the profile's API key or base URL.
    """
    common._require_settings_admin()
    from deeptutor.services.keypool import primary_api_key
    from deeptutor.services.llm.factory import fetch_models as fetch_llm_models

    base_url = (payload.base_url or "").strip()
    binding = (payload.binding or "").strip().lower() or "openai"
    from deeptutor.services.provider_registry import retired_model_binding

    if retired_model_binding(binding):
        raise HTTPException(400, "Select an API-key or local model connection.")

    api_key = payload.api_key
    llm_network = payload.llm_network
    api_format = (payload.api_format or "").strip().lower()
    if (payload.connection_id or payload.profile_id) and (
        api_key == CATALOG_SECRET_MASK or not api_format or llm_network is None or not base_url
    ):
        current = common.get_model_catalog_service().load()
        saved = common.get_settings_draft_service().load().get("catalog")

        def _find_record(cat: Any) -> dict[str, Any] | None:
            if not isinstance(cat, dict):
                return None
            if payload.connection_id:
                return next(
                    (
                        item
                        for item in cat.get("connections", []) or []
                        if isinstance(item, dict) and item.get("id") == payload.connection_id
                    ),
                    None,
                )
            service = cat.get("services", {}).get(payload.service, {})
            return next(
                (
                    item
                    for item in service.get("profiles", []) or []
                    if isinstance(item, dict) and item.get("id") == payload.profile_id
                ),
                None,
            )

        candidates = [rec for rec in (_find_record(saved), _find_record(current)) if rec]
        primary_record = candidates[0] if candidates else None
        if not api_format and primary_record:
            api_format = str(primary_record.get("api_format") or "")
        if llm_network is None:
            for rec in candidates:
                if rec.get("llm_network") is not None:
                    llm_network = rec.get("llm_network")
                    break
        if not base_url and primary_record:
            base_url = effective_provider_origin_url(primary_record, payload.service)
        if api_key == CATALOG_SECRET_MASK:
            key_record = next(
                (rec for rec in candidates if primary_api_key(rec.get("api_key"))),
                None,
            )
            if not key_record:
                raise HTTPException(400, "Saved credentials were not found. Enter the key again.")
            if not base_url:
                base_url = effective_provider_origin_url(
                    {"binding": binding, "api_format": api_format or "auto"}, payload.service
                )
            saved_origin_url = effective_provider_origin_url(key_record, payload.service)
            try:
                require_credential_origin(base_url, saved_origin_url)
            except CatalogCredentialOriginError as exc:
                raise HTTPException(400, str(exc)) from exc
            api_key = primary_api_key(key_record.get("api_key"))

    if not base_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="base_url is required for this provider.",
        )

    if api_key == CATALOG_SECRET_MASK:
        raise HTTPException(400, "Saved credentials were not found. Enter the key again.")
    from deeptutor.services.network_gateway_store import GatewayError, gateway_error_message

    try:
        model_ids = await fetch_llm_models(
            binding,
            base_url,
            api_key,
            api_format or "auto",
            llm_network=llm_network,
        )
    except GatewayError as exc:
        raise HTTPException(status_code=400, detail=gateway_error_message(exc)) from None
    except Exception as exc:  # noqa: BLE001 — surface any provider error as 502
        logger.exception("Failed to fetch models from %s", base_url)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Provider request failed: {exc}",
        ) from exc

    return {"models": [{"id": model_id, "name": model_id} for model_id in model_ids]}


class AutoDetectKeyPayload(BaseModel):
    api_key: str = ""
    hint_provider_id: str | None = None


from deeptutor.services.onboarding.free_tier_catalog import BY_ID

_OTHER_KEY_PROVIDERS = {
    "anthropic": ("anthropic", "https://api.anthropic.com/v1"),
    "openai": ("openai", "https://api.openai.com/v1"),
    "volcengine": ("volcengine", "https://ark.cn-beijing.volces.com/api/v3"),
    "moonshot": ("moonshot", "https://api.moonshot.cn/v1"),
}
_KEY_PREFIXES = (
    (r"AIza[0-9A-Za-z_-]{20,}", "gemini"),
    (r"gsk_[0-9A-Za-z_-]{16,}", "groq"),
    (r"ms-[0-9A-Za-z_-]{16,}", "modelscope"),
    (r"sk-ant-[0-9A-Za-z_-]{20,}", "anthropic"),
    (r"sk-or-v1-[0-9A-Za-z_-]{20,}", "openrouter"),
    (r"sk-(?:proj|svcacct|admin)-[0-9A-Za-z_-]{20,}", "openai"),
    (r"(?:sk|pk)-(?=[a-z]*[g-z])[a-z]{48}", "siliconflow"),
    (r"[0-9a-fA-F]{24,48}\.[0-9A-Za-z_-]{8,64}", "zhipu"),
    (r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", "volcengine"),
)


def _extract_probe_model_ids(result: dict[str, Any] | None) -> list[str]:
    if not isinstance(result, dict):
        return []
    raw_models = result.get("models")
    if not isinstance(raw_models, list):
        return []
    seen: set[str] = set()
    out: list[str] = []
    for item in raw_models:
        mid = str(item.get("id") if isinstance(item, dict) else item or "").strip()
        if mid and mid not in seen:
            seen.add(mid)
            out.append(mid)
    return out


@router.post(
    "/auto-detect-key",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.AutoDetectProviderForKeyResponse,
    response_model_exclude_unset=True,
)
async def auto_detect_provider_for_key(payload: AutoDetectKeyPayload):
    """Test exactly one official destination after a recognizable prefix or user selection."""
    common._require_settings_admin()
    key = payload.api_key.strip()
    empty = {
        "detected": False,
        "verified": False,
        "provider_id": None,
        "binding": None,
        "base_url": "",
        "models": [],
        "method": "unmatched",
    }
    if len(key) < 10 or len(key) > 4096 or any(ch.isspace() for ch in key):
        return {**empty, "probe_status": "invalid", "needs_provider_choice": False}
    prefix = next(
        (provider for pattern, provider in _KEY_PREFIXES if re.fullmatch(pattern, key)), None
    )
    hint = (payload.hint_provider_id or "").strip().lower()
    same_family = prefix == "siliconflow" and hint == "siliconflow-global"
    provider_id = hint or prefix
    if not provider_id or (prefix and hint and prefix != hint and not same_family):
        return {**empty, "probe_status": "choose_provider", "needs_provider_choice": True}
    if provider_id in BY_ID:
        provider = BY_ID[provider_id]
        binding, url = provider.binding, provider.base_url
    elif provider_id in _OTHER_KEY_PROVIDERS:
        binding, url = _OTHER_KEY_PROVIDERS[provider_id]
    else:
        return {**empty, "probe_status": "choose_provider", "needs_provider_choice": True}

    from deeptutor.services.network_gateway_store import GatewayError
    from deeptutor.services.settings.provider_probe import probe_provider

    try:
        result = await asyncio.wait_for(
            probe_provider(binding, url, key, "auto", quick_probe=True), timeout=5.5
        )
    except TimeoutError:
        result = {"status": "timeout"}
    except GatewayError:
        result = {"status": "http_error"}
    status = result.get("status", "unavailable")
    return {
        "detected": True,
        "verified": status == "connected",
        "provider_id": provider_id,
        "binding": binding,
        "base_url": url,
        "models": _extract_probe_model_ids(result),
        "method": "hint" if hint else "prefix",
        "probe_status": status,
        "needs_provider_choice": False,
    }


@router.get(
    "/live-provider-catalog",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.GetLiveProviderCatalogEndpointResponse,
    response_model_exclude_unset=True,
)
async def get_live_provider_catalog_endpoint(refresh: bool = Query(default=False)):
    """Return zero-key live model catalogs for all supported official providers.

    Auto-syncs from public model registries (cached 6h on disk; force-refreshable
    with ``?refresh=true``) so onboarding never shows stale or misclassified models.
    """
    common._require_settings_admin()
    from deeptutor.services.settings.live_provider_catalog import (
        get_live_provider_catalog,
    )

    return await get_live_provider_catalog(force_refresh=refresh)


@router.post(
    "/model-capabilities",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.ResolveModelCapabilitiesResponse,
    response_model_exclude_unset=True,
)
async def resolve_model_capabilities(payload: ModelCapabilitiesQuery):
    """What the built-in capability tables assume for one provider/model pair.

    The settings UI shows these as the value "Auto" resolves to next to each
    per-model override, so a user can see what they are overriding.
    """
    from deeptutor.services.llm.capabilities import effective_capabilities

    def _resolve_sync():
        common._require_settings_admin()
        binding = (payload.binding or "").strip().lower() or "openai"
        model = (payload.model or "").strip()
        return {
            "binding": binding,
            "model": model,
            "defaults": effective_capabilities(binding, model),
        }

    return await asyncio.to_thread(_resolve_sync)
