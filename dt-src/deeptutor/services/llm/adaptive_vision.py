"""Adaptive vision capability gating and model-catalog VLM fallback resolution.

Prevents text-only primary models (including vendor-prefixed names such as
``Pro/deepseek-ai/DeepSeek-V3``, ``deepseek/deepseek-chat``, ``deepseek-flash``,
and non-VL ``qwen`` models) from receiving image payloads and stalling for a
timeout. When ``image_description_model`` is unset and the active primary LLM
is text-only, scans ``model_catalog`` for the first enabled, credentialed
vision-capable model and wraps it in ``_ImageDescriptionClient``.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

_TEXT_ONLY_DEEPSEEK_SAFE_VISION_PREFIXES = (
    "deepseek-v4.1-flash",
)

_LOCAL_BINDINGS = frozenset({"ollama", "lm_studio", "vllm", "llama_cpp", "lemonade", "ovms"})


def _normalize_leaf_model(model: str | None) -> tuple[str, str]:
    """Return ``(leaf, base)`` normalized lower-case identifiers."""
    raw = str(model or "").strip().lower().removeprefix("models/")
    leaf = raw.split("/")[-1]
    base = leaf.split(":", 1)[0]
    return leaf, base


def is_known_text_only_model(model: str | None) -> bool:
    """Return True when the leaf model family is known to be text-only."""
    leaf, base = _normalize_leaf_model(model)
    if not base:
        return False

    if "-vl" in base or "-vision" in base or base.startswith("qwen-vl"):
        return False

    if base.startswith("deepseek"):
        return not any(base.startswith(ok) for ok in _TEXT_ONLY_DEEPSEEK_SAFE_VISION_PREFIXES)

    if base.startswith("qwen") or base.startswith("qwq"):
        return not base.startswith("qwen3.8-max")

    if base.startswith("gpt-3.5"):
        return True

    if base.startswith("gemma") and not base.startswith(("gemma3", "gemma-3", "gemma4", "gemma-4")):
        return True

    return False


def model_accepts_vision(
    binding: str | None,
    model: str | None,
    *,
    declared_vision: bool | None = None,
) -> bool:
    """Strict vision check honoring explicit declaration and leaf model family."""
    if declared_vision is True:
        return True
    if declared_vision is False:
        return False
    if is_known_text_only_model(model):
        return False
    from deeptutor.services.llm.capabilities import supports_vision

    return bool(supports_vision(binding or "openai", model))


def has_usable_credentials(config: Any) -> bool:
    """Check whether *config* has usable credentials or explicit local endpoint."""
    from deeptutor.services.keypool import primary_api_key

    provider_mode = str(getattr(config, "provider_mode", "") or "").strip().lower()
    binding = str(getattr(config, "binding", "") or "").strip().lower()
    if provider_mode == "oauth":
        return True
    if provider_mode == "local" or binding in _LOCAL_BINDINGS:
        url = str(getattr(config, "base_url", None) or getattr(config, "effective_url", None) or "").strip()
        return bool(url)
    return bool(primary_api_key(getattr(config, "api_key", None)))


def _is_local_config(config: Any, provider_hint: str = "") -> bool:
    provider_mode = str(getattr(config, "provider_mode", "") or "").strip().lower()
    binding = str(getattr(config, "binding", "") or "").strip().lower()
    hint = str(provider_hint or "").strip().lower()
    return provider_mode == "local" or binding in _LOCAL_BINDINGS or hint in _LOCAL_BINDINGS


def _active_option_meta(catalog: dict[str, Any], options: list[dict[str, Any]]) -> dict[str, Any] | None:
    active = catalog.get("services", {}).get("llm", {}) if isinstance(catalog, dict) else {}
    ap = str(active.get("active_profile_id") or "").strip()
    am = str(active.get("active_model_id") or "").strip()
    for opt in options:
        if opt.get("is_active_default"):
            return opt
        if ap and am and opt.get("profile_id") == ap and opt.get("model_id") == am:
            return opt
    return None


def _option_meta_for_config(
    catalog: dict[str, Any],
    options: list[dict[str, Any]],
    cfg: Any,
) -> dict[str, Any] | None:
    profile_id = str(getattr(cfg, "profile_id", None) or "").strip()
    model_id = str(getattr(cfg, "model_id", None) or "").strip()
    if profile_id and model_id:
        for opt in options:
            if opt.get("profile_id") == profile_id and opt.get("model_id") == model_id:
                return opt
    return _active_option_meta(catalog, options)


def primary_llm_supports_vision_strict() -> bool:
    """Return True iff the active chat LLM (turn-scoped or default) genuinely supports vision."""
    try:
        from deeptutor.services.config import model_catalog as model_catalog_mod
        from deeptutor.services.llm import client as llm_client_mod
        from deeptutor.services.llm import config as llm_config_mod
        from deeptutor.services.model_selection.llm import list_llm_options

        scoped_cfg = llm_config_mod.get_scoped_llm_config()
        if scoped_cfg is not None:
            cfg = scoped_cfg
            client = None
        else:
            client = llm_client_mod.get_llm_client()
            if client is None:
                return False
            cfg = getattr(client, "config", None)
        model_name = getattr(cfg, "model", None)
        binding = getattr(cfg, "binding", None) or "openai"

        declared_vision: bool | None = None
        cfg_meta = getattr(cfg, "metadata", None)
        cfg_caps = cfg_meta.get("capabilities") if isinstance(cfg_meta, dict) else None
        if isinstance(cfg_caps, dict) and isinstance(cfg_caps.get("vision"), bool):
            declared_vision = cfg_caps["vision"]
        try:
            catalog = model_catalog_mod.get_model_catalog_service().load()
            listing = list_llm_options(catalog)
            matched_opt = _option_meta_for_config(catalog, list(listing.get("options") or []), cfg)
            if matched_opt is not None and isinstance(matched_opt.get("declared_vision"), bool):
                declared_vision = matched_opt["declared_vision"]
        except Exception:  # noqa: BLE001
            pass

        if not model_accepts_vision(binding, model_name, declared_vision=declared_vision):
            return False
        if declared_vision is True:
            return True
        if client is not None:
            return bool(client.supports_multimodal_images())
        return True
    except Exception:  # noqa: BLE001
        return False


def resolve_adaptive_vision_client() -> tuple[Any | None, str, str]:
    """Resolve ``(client, source_tag, model_name)`` for multimodal image calls.

    Order:
    1. Explicit ``image_description_model`` from document parsing settings.
    2. Active request-scoped chat LLM (when a per-turn model override is active
       and strictly vision-capable + credentialed).
    3. Active primary default LLM (only if strictly vision-capable).
    4. First enabled, credentialed vision-capable option in ``model_catalog``
       (preferring remote credentialed VLM over unverified local fallback).
    """
    from deeptutor.services.config import model_catalog as model_catalog_mod
    from deeptutor.services.config import runtime_settings as runtime_settings_mod
    from deeptutor.services.llm import client as llm_client_mod
    from deeptutor.services.llm import config as llm_config_mod
    from deeptutor.services.llm import image_description as image_desc_mod
    from deeptutor.services.model_selection import llm as llm_sel_mod
    from deeptutor.services.model_selection import runtime as sel_runtime_mod

    # 1. Explicit dedicated VLM
    try:
        doc_settings = runtime_settings_mod.load_document_parsing_settings() or {}
        if doc_settings.get("image_description_model"):
            dedicated = image_desc_mod.get_image_description_client()
            if dedicated is not None and dedicated.supports_multimodal_images():
                model_name = str(getattr(getattr(dedicated, "config", None), "model", "") or "image_description_model")
                logger.info("Adaptive vision selected dedicated image_description_model=%s", model_name)
                return dedicated, "image_description_model", model_name
    except Exception as exc:  # noqa: BLE001
        logger.debug("Dedicated image_description_model resolution skipped (%s): %s", type(exc).__name__, exc)

    # Load catalog options once for steps 2, 3 & 4
    catalog: dict[str, Any] = {}
    options: list[dict[str, Any]] = []
    try:
        catalog = model_catalog_mod.get_model_catalog_service().load()
        options = list((llm_sel_mod.list_llm_options(catalog) or {}).get("options") or [])
    except Exception as exc:  # noqa: BLE001
        logger.debug("Catalog load in adaptive_vision skipped (%s): %s", type(exc).__name__, exc)

    # 2. Active request-scoped turn LLM (e.g. model chosen in chat composer)
    try:
        scoped_cfg = llm_config_mod.get_scoped_llm_config()
        if scoped_cfg is not None:
            model_name = str(getattr(scoped_cfg, "model", "") or "")
            binding = str(getattr(scoped_cfg, "binding", "") or "openai")
            scoped_opt = _option_meta_for_config(catalog, options, scoped_cfg)
            declared_vision = (
                scoped_opt.get("declared_vision")
                if scoped_opt is not None and isinstance(scoped_opt.get("declared_vision"), bool)
                else None
            )
            if (
                model_name
                and model_accepts_vision(binding, model_name, declared_vision=declared_vision)
                and has_usable_credentials(scoped_cfg)
            ):
                client = image_desc_mod._ImageDescriptionClient(scoped_cfg, configure_env=False)
                logger.info("Adaptive vision using vision-capable active_turn_llm=%s", model_name)
                return client, "active_turn_llm", model_name
    except Exception as exc:  # noqa: BLE001
        logger.debug("Active turn LLM vision check skipped (%s): %s", type(exc).__name__, exc)

    active_opt = _active_option_meta(catalog, options)

    # 3. Active primary default LLM if genuinely vision-capable
    try:
        primary_client = llm_client_mod.get_llm_client()
        if primary_client is not None:
            cfg = getattr(primary_client, "config", None)
            model_name = str(getattr(cfg, "model", "") or "")
            binding = str(getattr(cfg, "binding", "") or "openai")
            declared_vision = (
                active_opt.get("declared_vision")
                if active_opt is not None and isinstance(active_opt.get("declared_vision"), bool)
                else None
            )
            if model_accepts_vision(binding, model_name, declared_vision=declared_vision):
                if declared_vision is True or primary_client.supports_multimodal_images():
                    logger.info("Adaptive vision using vision-capable primary_llm=%s", model_name)
                    # Scope mandatory images to this use. Never mutate the shared chat client.
                    if isinstance(cfg, llm_config_mod.LLMConfig):
                        primary_client = image_desc_mod._ImageDescriptionClient(cfg, configure_env=False)
                    return primary_client, "primary_llm", model_name
    except Exception as exc:  # noqa: BLE001
        logger.debug("Primary LLM vision check skipped (%s): %s", type(exc).__name__, exc)

    # 3. Scan catalog for enabled, credentialed vision-capable fallback
    remote_candidates: list[tuple[Any, str]] = []
    local_candidates: list[tuple[Any, str]] = []
    for opt in options:
        if opt.get("is_active_default"):
            continue
        provider = str(opt.get("provider") or "")
        model_val = str(opt.get("model") or "")
        declared = opt.get("declared_vision") if isinstance(opt.get("declared_vision"), bool) else None
        if not model_accepts_vision(provider, model_val, declared_vision=declared):
            continue
        profile_id = str(opt.get("profile_id") or "").strip()
        model_id = str(opt.get("model_id") or "").strip()
        if not profile_id or not model_id:
            continue
        try:
            cfg = sel_runtime_mod.resolve_llm_config_for_selection(
                llm_sel_mod.LLMSelection(profile_id=profile_id, model_id=model_id)
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug(
                "Catalog vision candidate %s/%s skipped (%s): %s",
                profile_id,
                model_id,
                type(exc).__name__,
                exc,
            )
            continue
        if not has_usable_credentials(cfg):
            continue
        if declared is not True and is_known_text_only_model(cfg.model):
            continue
        if _is_local_config(cfg, provider):
            local_candidates.append((cfg, cfg.model))
        else:
            remote_candidates.append((cfg, cfg.model))

    chosen = remote_candidates[0] if remote_candidates else (local_candidates[0] if local_candidates else None)
    if chosen is not None:
        chosen_cfg, chosen_model = chosen
        client = image_desc_mod._ImageDescriptionClient(chosen_cfg, configure_env=False)
        logger.info("Adaptive vision routed text-only primary to catalog_vision_fallback=%s", chosen_model)
        return client, "catalog_vision_fallback", chosen_model

    return None, "none", ""


__all__ = [
    "has_usable_credentials",
    "is_known_text_only_model",
    "model_accepts_vision",
    "primary_llm_supports_vision_strict",
    "resolve_adaptive_vision_client",
]
