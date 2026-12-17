"""Local networking and connection preferences."""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from deeptutor.api.contracts.responses import settings as settings_responses
from deeptutor.api.routers.auth import require_admin
from deeptutor.services.config.origins import normalize_origins

from . import common

router = APIRouter()


class NetworkSettingsUpdate(BaseModel):
    backend_port: int = Field(ge=1, le=65535)
    frontend_port: int = Field(ge=1, le=65535)
    public_api_base: str = ""
    cors_origins: list[str] = Field(default_factory=list)
    ssrf_allow_proxy_fake_ip: bool | None = None
    ssrf_lan_whitelist: list[str] | None = None


def _api_base_source(system: dict[str, Any]) -> str:
    if system.get("next_public_api_base_external"):
        return "next_public_api_base_external"
    if system.get("next_public_api_base"):
        return "next_public_api_base"
    return "default_backend_url"


def _network_settings_payload() -> dict[str, Any]:
    service = common.get_runtime_settings_service()
    file_system = service.load_system(include_process_overrides=False)
    effective_system = service.load_system(include_process_overrides=True)
    auth = service.load_auth(include_process_overrides=True)
    backend_url = f"http://localhost:{effective_system['backend_port']}"
    browser_api_base = (
        effective_system["next_public_api_base_external"]
        or effective_system["next_public_api_base"]
        or backend_url
    )
    cors_origins = normalize_origins(
        [effective_system["cors_origin"], effective_system["cors_origins"]]
    )
    auth_enabled = bool(auth["enabled"])
    cookie_secure = bool(auth["cookie_secure"])
    return {
        "settings": {
            "backend_port": file_system["backend_port"],
            "frontend_port": file_system["frontend_port"],
            "public_api_base": file_system["next_public_api_base_external"],
            "cors_origins": normalize_origins(
                [file_system["cors_origin"], file_system["cors_origins"]]
            ),
            "ssrf_allow_proxy_fake_ip": bool(file_system["ssrf_allow_proxy_fake_ip"]),
            "ssrf_lan_whitelist": list(file_system["ssrf_lan_whitelist"]),
        },
        "effective": {
            "backend_url": backend_url,
            "frontend_url": f"http://localhost:{effective_system['frontend_port']}",
            "browser_api_base": browser_api_base,
            "api_base_source": _api_base_source(effective_system),
            "cors_mode": "explicit" if auth_enabled else "permissive",
            "cors_origins": cors_origins,
            "allow_remote_http_origins": not auth_enabled,
            "ssrf_allow_proxy_fake_ip": bool(effective_system["ssrf_allow_proxy_fake_ip"]),
            "ssrf_lan_whitelist": list(effective_system["ssrf_lan_whitelist"]),
        },
        "auth": {
            "enabled": auth_enabled,
            "cookie_secure": cookie_secure,
            "cookie_samesite": "none" if cookie_secure else "lax",
            "cross_site_cookie_ready": bool(auth_enabled and cookie_secure),
        },
        "restart_required": True,
    }


@router.get(
    "/network",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.GetNetworkSettingsResponse,
    response_model_exclude_unset=True,
)
def get_network_settings():
    common._require_settings_admin()
    return _network_settings_payload()


@router.post(
    "/network/local-proxies",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.DetectLocalProxiesResponse,
    response_model_exclude_unset=True,
)
async def detect_local_proxies():
    """On-demand, local forwarding check; no system settings or external requests."""
    common._require_settings_admin()
    from deeptutor.services.model_network import detect_local_model_proxies

    return await detect_local_model_proxies()


class GatewayChange(BaseModel):
    revision: str = Field(max_length=64)
    mode: Literal["inherit", "direct", "local_proxy", "smart_domestic_direct"]
    onboarding: Literal["done", "skipped"] | None = None
    local_proxy_url: str | None = Field(default=None, max_length=256)
    smart_domestic_direct: bool | None = None


async def _gateway_call(action, *args, **kwargs):
    from deeptutor.services.network_gateway_store import GatewayError

    try:
        return await asyncio.to_thread(action, *args, **kwargs)
    except GatewayError as exc:
        raise HTTPException(
            status_code=409 if str(exc) == "settings_changed" else 400, detail=str(exc)
        ) from None
    except Exception:
        # Do not return exception URLs, node credentials, or subprocess arguments.
        raise HTTPException(status_code=503, detail="gateway_operation_failed") from None


@router.get(
    "/network/gateway",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.GatewayStatusResponse,
    response_model_exclude_unset=True,
)
async def gateway_status():
    common._require_settings_admin()
    from deeptutor.services.network_gateway import get_network_gateway

    result = await _gateway_call(get_network_gateway().status)
    catalog = common.get_model_catalog_service().load()
    llm = catalog.get("services", {}).get("llm", {})
    result["needs_setup"] = result["onboarding"] == "pending" and not llm.get("active_model_id")
    return result


@router.put(
    "/network/gateway",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.ChangeGatewayResponse,
    response_model_exclude_unset=True,
)
async def change_gateway(payload: GatewayChange):
    common._require_settings_admin()
    from deeptutor.services.network_gateway import get_network_gateway

    return await _gateway_call(get_network_gateway().change, **payload.model_dump())


@router.put(
    "/network",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.UpdateNetworkSettingsResponse,
    response_model_exclude_unset=True,
)
async def update_network_settings(payload: NetworkSettingsUpdate):
    def _update_sync():
        from deeptutor.utils.net_guard import validate_lan_whitelist

        common._require_settings_admin()
        service = common.get_runtime_settings_service()
        current = service.load_system(include_process_overrides=False)
        next_allow_fake_ip = (
            bool(payload.ssrf_allow_proxy_fake_ip)
            if payload.ssrf_allow_proxy_fake_ip is not None
            else bool(current.get("ssrf_allow_proxy_fake_ip", False))
        )
        if payload.ssrf_lan_whitelist is not None:
            try:
                next_lan_whitelist = validate_lan_whitelist(payload.ssrf_lan_whitelist)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from None
        else:
            next_lan_whitelist = list(current.get("ssrf_lan_whitelist") or [])
        service.save_system(
            {
                **current,
                "backend_port": payload.backend_port,
                "frontend_port": payload.frontend_port,
                "next_public_api_base_external": payload.public_api_base.strip(),
                "cors_origin": "",
                "cors_origins": normalize_origins(payload.cors_origins),
                "ssrf_allow_proxy_fake_ip": next_allow_fake_ip,
                "ssrf_lan_whitelist": next_lan_whitelist,
            }
        )
        return _network_settings_payload()

    return await asyncio.to_thread(_update_sync)
