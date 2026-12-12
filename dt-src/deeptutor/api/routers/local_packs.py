"""Unified local asset packs v2 router (``/api/local-packs``).

Exposes v2 pack inventory, installation, cancellation, and safe uninstall
(returning HTTP 409 ``pack_in_use`` when locked/active) while keeping
``/api/voice/local-packs/*`` 100% compatible.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter()


class LocalPackDisplayName(BaseModel):
    model_config = ConfigDict(extra="forbid")

    zh: str
    en: str


class LocalPackSourceEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    mirror_id: str = ""
    region: str = ""
    url: str


class LocalPackFileEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    relative_path: str
    size_bytes: int
    sha256: str
    sources: list[LocalPackSourceEntry] = Field(default_factory=list)


class LocalPackVoiceEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    label: str
    lang: str
    gender: str
    file: str


class LocalPackRuntimeState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["not_installed", "downloading", "verifying", "ready", "corrupted", "removing"]
    downloaded_bytes: int = 0
    verified_at: str | None = None
    error_code: str | None = None


class LocalPackV2Item(BaseModel):
    model_config = ConfigDict(extra="ignore")

    schema_version: int = 2
    asset_domain: str
    pack_id: str
    display_name: LocalPackDisplayName
    engine: str
    license_spdx: str
    gpl_free_verified: bool
    revision: str
    source_repo: str = ""
    mirrors: list[str] = Field(default_factory=list)
    archive_format: str = "none"
    total_bytes: int = 0
    min_ram_gb: int = 4
    sample_rate: int = 24000
    languages: list[str] = Field(default_factory=list)
    voices: list[LocalPackVoiceEntry] = Field(default_factory=list)
    files: list[LocalPackFileEntry] = Field(default_factory=list)
    install_dir_rel: str = ""
    model_alias: str | None = None
    mutex_group: str | None = None
    requires_packs: list[str] = Field(default_factory=list)
    platforms: list[str] = Field(default_factory=list)
    accel_backend: str | None = None
    fallback_pack_id: str | None = None
    entrypoint_rel: str | None = None
    promoted: bool | None = None
    runtime_state: LocalPackRuntimeState


class LocalPacksV2ListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: int = 2
    packs: list[LocalPackV2Item]
    onnx_runtime_available: bool = False
    os_native_available: bool = False


class LocalPackConflictError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    detail: str
    pack: LocalPackV2Item


def _to_pack_v2_model(raw: dict[str, Any]) -> LocalPackV2Item:
    return LocalPackV2Item(
        schema_version=int(raw.get("schema_version", 2)),
        asset_domain=str(raw.get("asset_domain", "")),
        pack_id=str(raw["pack_id"]),
        display_name=LocalPackDisplayName(**(raw.get("display_name") or {"zh": "", "en": ""})),
        engine=str(raw.get("engine") or ""),
        license_spdx=str(raw.get("license_spdx") or ""),
        gpl_free_verified=bool(raw.get("gpl_free_verified", True)),
        revision=str(raw.get("revision") or ""),
        source_repo=str(raw.get("source_repo") or ""),
        mirrors=[str(m) for m in (raw.get("mirrors") or [])],
        archive_format=str(raw.get("archive_format") or "none"),
        total_bytes=int(raw.get("total_bytes") or 0),
        min_ram_gb=int(raw.get("min_ram_gb") or 4),
        sample_rate=int(raw.get("sample_rate") or 24000),
        languages=[str(lang) for lang in (raw.get("languages") or [])],
        voices=[LocalPackVoiceEntry(**v) for v in (raw.get("voices") or [])],
        files=[LocalPackFileEntry(**f) for f in (raw.get("files") or [])],
        install_dir_rel=str(raw.get("install_dir_rel") or ""),
        model_alias=raw.get("model_alias"),
        mutex_group=raw.get("mutex_group"),
        requires_packs=[str(p) for p in (raw.get("requires_packs") or [])],
        platforms=[str(p) for p in (raw.get("platforms") or [])],
        accel_backend=raw.get("accel_backend"),
        fallback_pack_id=raw.get("fallback_pack_id"),
        entrypoint_rel=raw.get("entrypoint_rel"),
        promoted=raw.get("promoted"),
        runtime_state=LocalPackRuntimeState(**raw["runtime_state"]),
    )


@router.get(
    "",
    response_model=LocalPacksV2ListResponse,
    operation_id="list_local_packs_v2",
    openapi_extra={"x-contract-surface": "browser"},
)
def get_local_packs_v2(
    domain: str | None = Query(default=None, description="Optional asset domain or alias filter"),
) -> LocalPacksV2ListResponse:
    """List v2 local asset packs and their live installation/verification state."""
    from deeptutor.services.assets.pack_manager import list_packs_v2
    from deeptutor.services.voice.adapters.local_onnx import is_local_onnx_runtime_available
    from deeptutor.services.voice.adapters.os_native import is_os_native_tts_supported

    packs = [_to_pack_v2_model(p) for p in list_packs_v2(domain=domain)]
    return LocalPacksV2ListResponse(
        schema_version=2,
        packs=packs,
        onnx_runtime_available=is_local_onnx_runtime_available(),
        os_native_available=is_os_native_tts_supported(),
    )


@router.post(
    "/{pack_id}/install",
    response_model=LocalPackV2Item,
    operation_id="install_local_pack_v2",
    openapi_extra={"x-contract-surface": "browser"},
)
async def install_local_pack_v2_endpoint(pack_id: str) -> LocalPackV2Item:
    """Start on-demand download + SHA-256 verification for a local pack."""
    from deeptutor.services.assets.pack_manager import install_pack

    try:
        state = await install_pack(pack_id)
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="install_failed") from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _to_pack_v2_model(state)


@router.post(
    "/{pack_id}/cancel",
    response_model=LocalPackV2Item,
    operation_id="cancel_local_pack_v2",
    openapi_extra={"x-contract-surface": "browser"},
)
async def cancel_local_pack_v2_endpoint(pack_id: str) -> LocalPackV2Item:
    """Cancel an in-progress local pack download."""
    from deeptutor.services.assets.pack_manager import cancel_pack

    try:
        state = await cancel_pack(pack_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _to_pack_v2_model(state)


@router.delete(
    "/{pack_id}",
    response_model=LocalPackV2Item,
    responses={409: {"model": LocalPackConflictError}},
    operation_id="delete_local_pack_v2",
    openapi_extra={"x-contract-surface": "browser"},
)
async def delete_local_pack_v2_endpoint(pack_id: str):
    """Unload domain hooks and uninstall a local pack from disk."""
    from deeptutor.services.assets.pack_manager import uninstall_pack

    try:
        state = await uninstall_pack(pack_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    model = _to_pack_v2_model(state)
    if (state.get("runtime_state") or {}).get("error_code") == "pack_in_use":
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": "pack_in_use", "pack": model.model_dump()},
        )
    return model
