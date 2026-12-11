"""Loopback-admin API router for supervising the built-in ``llama-server`` runtime."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from deeptutor.api.local_origin_guard import (
    FRONTEND_HOST_HEADER,
    extract_hostname,
    is_loopback_hostname,
)
from deeptutor.api.routers.auth import require_admin
from deeptutor.runtime.home import get_runtime_home
from deeptutor.services.hardware.probe import GIB, get_hardware_report
from deeptutor.services.llm.local_llama_supervisor import (
    LlamaLaunchError,
    get_local_llama_supervisor,
)

logger = logging.getLogger(__name__)

router = APIRouter()

_LLAMA_DOMAINS = frozenset({"local_llm", "local_vlm", "local_engine"})


def _require_loopback_admin(request: Request) -> None:
    peer = request.client.host if request.client else ""
    forwarded_host = request.headers.get(FRONTEND_HOST_HEADER, "")
    if not (peer == "testclient" or is_loopback_hostname(peer)) or (
        forwarded_host and not is_loopback_hostname(extract_hostname(forwarded_host))
    ):
        raise HTTPException(
            status_code=403,
            detail="Only a local administrator can manage the built-in llama-server.",
        )


def _classify_hardware_tier(report: dict[str, Any]) -> dict[str, Any]:
    mem = report.get("memory") or {}
    cpu = report.get("cpu") or {}
    system = report.get("system") or {}
    gpus = report.get("gpus") or []

    ram_bytes = int(mem.get("installed_bytes") or mem.get("total_bytes") or 0)
    ram_gb = round(ram_bytes / GIB, 1) if ram_bytes > 0 else 0.0
    avx2 = cpu.get("avx2")

    dedicated_vram_bytes = 0
    uma_vram_bytes = 0
    for gpu in gpus:
        if not isinstance(gpu, dict):
            continue
        tb = int(gpu.get("total_bytes") or 0)
        kind = str(gpu.get("memory_kind") or "")
        if kind == "dedicated":
            dedicated_vram_bytes = max(dedicated_vram_bytes, tb)
        elif kind == "unified" and gpu.get("backend") == "mps":
            uma_vram_bytes = max(uma_vram_bytes, int(tb * 0.7))

    effective_vram_bytes = dedicated_vram_bytes or uma_vram_bytes
    vram_gb = round(effective_vram_bytes / GIB, 1) if effective_vram_bytes > 0 else 0.0

    # Tier 0: < 8 GiB RAM or no AVX2 on x86 -> Cloud / Sample Packs recommended
    # Tier 1: >= 8 GiB RAM (with AVX2 on x86, or ARM64) -> Lucern-Tutor-4B-v2 Q4_K_M
    # Tier 2: >= 16 GiB RAM and (>= 6 GiB dedicated VRAM or Apple Silicon >= 16 GiB UMA) -> 4B + 8B-VL
    if ram_gb < 8.0 or (avx2 is False and system.get("os") != "Darwin"):
        tier = 0
        recommended_pack_id: str | None = None
        vlm_capable = False
    elif ram_gb >= 15.5 and (dedicated_vram_bytes >= int(5.5 * GIB) or uma_vram_bytes >= int(10.5 * GIB)):
        tier = 2
        recommended_pack_id = "lucern-tutor-4b-v2-q4km"
        vlm_capable = True
    else:
        tier = 1
        recommended_pack_id = "lucern-tutor-4b-v2-q4km"
        vlm_capable = False

    return {
        "tier": tier,
        "tier_label": f"Tier {tier}",
        "ram_gb": ram_gb,
        "vram_gb": vram_gb,
        "avx2": avx2,
        "gpus": gpus,
        "recommended_pack_id": recommended_pack_id,
        "vlm_capable": vlm_capable,
    }


def _list_llama_packs() -> list[dict[str, Any]]:
    try:
        from deeptutor.services.assets import pack_manager

        list_v2 = getattr(pack_manager, "list_packs_v2", None)
        if callable(list_v2):
            return [
                p
                for p in list_v2()
                if isinstance(p, dict) and p.get("asset_domain") in _LLAMA_DOMAINS
            ]
    except Exception:
        pass
    try:
        from deeptutor.services.voice.local_packs import list_local_voice_packs

        return [
            p
            for p in list_local_voice_packs()
            if isinstance(p, dict) and p.get("asset_domain") in _LLAMA_DOMAINS
        ]
    except Exception:
        return []


def _activate_llama_in_catalog(status: dict[str, Any]) -> bool:
    from deeptutor.api.routers.settings_domains import common
    from deeptutor.api.routers.settings_domains.catalog import _runtime_catalog_write
    from deeptutor.services.settings.provider_edit import merge_provider_edit

    port = status.get("port")
    pack_id = str(status.get("pack_id") or "")
    model_alias = str(status.get("model_alias") or pack_id)
    active_ctx = int(status.get("active_ctx") or 8192)
    is_vlm = bool(status.get("is_vlm"))
    if not port or not model_alias:
        return False

    service = common.get_model_catalog_service()
    profile_id = "lucern-local-llamacpp"
    model_id = f"local-{pack_id}"

    def _bind(current: dict[str, Any]) -> None:
        profiles = current["services"]["llm"]["profiles"]
        old = next((p for p in profiles if p.get("id") == profile_id), {})
        models = [m for m in old.get("models", []) if m.get("id") != model_id]
        models.append(
            {
                "id": model_id,
                "name": model_alias,
                "model": model_alias,
                "capabilities": {"tools": True, "vision": is_vlm},
                "probe_info": {"effective_num_ctx": active_ctx},
            }
        )
        # Never persist plaintext ephemeral LLAMA_API_KEY to disk (Vault may be locked
        # and the token rotates per launch). Runtime callers use the in-memory supervisor key.
        profile = {
            **old,
            "id": profile_id,
            "name": "Lucern Local (llama.cpp)",
            "binding": "llama_cpp",
            "provider": "llama_cpp",
            "base_url": f"http://127.0.0.1:{port}/v1",
            "api_key": "",
            "models": models,
        }
        current.update(
            merge_provider_edit(
                current,
                "llm",
                profile,
                active_model_id=model_id,
                activate=True,
            )
        )

    with _runtime_catalog_write():
        service.update(_bind)
    return True


class LocalLlamaStartPayload(BaseModel):
    pack_id: str = Field(default="lucern-tutor-4b-v2-q4km", min_length=1, max_length=128)
    activate_in_catalog: bool = True
    ctx_override: int | None = Field(default=None, ge=2048, le=131072)


@router.get("/status", dependencies=[Depends(require_admin)])
async def get_local_llama_status(request: Request) -> dict[str, Any]:
    """Return Tier 0/1/2 hardware recommendation, local LLM/VLM/engine packs, and supervisor state."""
    _require_loopback_admin(request)
    report = await asyncio.to_thread(get_hardware_report, get_runtime_home())
    hardware = _classify_hardware_tier(report)
    packs = await asyncio.to_thread(_list_llama_packs)
    supervisor = get_local_llama_supervisor().status()
    return {
        "hardware": hardware,
        "packs": packs,
        "supervisor": supervisor,
    }


@router.post("/start", dependencies=[Depends(require_admin)])
async def start_local_llama(
    payload: LocalLlamaStartPayload,
    request: Request,
) -> dict[str, Any]:
    """Start or swap the supervised ``llama-server`` for *pack_id*."""
    _require_loopback_admin(request)
    supervisor = get_local_llama_supervisor()
    try:
        status = await supervisor.start(payload.pack_id, ctx_override=payload.ctx_override)
    except LlamaLaunchError as exc:
        http_status = (
            503
            if exc.error_code == "insufficient_free_ram_close_apps"
            else (
                409
                if exc.error_code in {"pack_not_installed", "engine_not_installed", "pack_incomplete"}
                else 400
            )
        )
        raise HTTPException(
            status_code=http_status,
            detail={
                "code": exc.error_code,
                "error_code": exc.error_code,
                "message": str(exc),
            },
        ) from exc

    catalog_activated = False
    if payload.activate_in_catalog and status.get("status") == "ready":
        try:
            catalog_activated = await asyncio.to_thread(_activate_llama_in_catalog, status)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed activating local llama-server in model_catalog: %s", exc)
            catalog_activated = False

    return {
        "supervisor": status,
        "catalog_activated": catalog_activated,
    }


@router.post("/stop", dependencies=[Depends(require_admin)])
async def stop_local_llama(request: Request) -> dict[str, Any]:
    """Stop the supervised ``llama-server`` cleanly."""
    _require_loopback_admin(request)
    status = await get_local_llama_supervisor().stop(reason="api_stop")
    return {"supervisor": status}
