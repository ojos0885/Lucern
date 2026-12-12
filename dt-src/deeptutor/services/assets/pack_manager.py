"""Neutral v2 facade for local asset packs (LLM, VLM, engine binaries, TTS, OCR, ASR).

Wraps :mod:`deeptutor.services.voice.local_packs` and
:mod:`deeptutor.services.asset_path_resolver` so ``routers/local_packs.py`` and
``LocalLlamaSupervisor`` share one canonical v2 contract while keeping
``routers/voice.py`` (``/api/voice/local-packs/*``) 100% v1-compatible.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from deeptutor.services.asset_path_resolver import resolve_asset_path, validate_safe_relpath
from deeptutor.services.voice.local_packs import (
    DOMAIN_ALIASES,
    PACK_ID_ALIASES,
    cancel_local_pack_install_v2,
    detect_local_pack_artifacts,
    get_pack_spec,
    get_pack_status_v2,
    is_local_voice_pack_ready,
    list_local_packs_v2,
    normalize_asset_domain,
    pack_install_dir,
    register_pack_unload_hook,
    resolve_pack_id,
    start_local_pack_install_v2,
    uninstall_local_pack_v2,
    unregister_pack_unload_hook,
    verify_local_voice_pack,
)


def list_packs_v2(*, domain: str | None = None) -> list[dict[str, Any]]:
    """Return full v2 pack descriptors + live runtime_state, optionally filtered by domain."""
    return list_local_packs_v2(asset_domain=domain)


def get_pack_v2(pack_id: str) -> dict[str, Any]:
    """Return full v2 pack descriptor + live runtime_state for *pack_id*."""
    return get_pack_status_v2(pack_id)


def _resolve_pack_file(
    *,
    pack_id: str,
    spec: dict[str, Any],
    pack_dir: Path,
    rel: str,
) -> tuple[Path | None, str]:
    safe_rel = validate_safe_relpath(rel, field_name="relpath")
    direct = (pack_dir / safe_rel).resolve()
    if direct.is_relative_to(pack_dir.resolve()) and direct.is_file():
        return direct, "runtime_cache"

    forge_rel = str(spec.get("forge_relpath") or "").strip() or None
    install_dir_rel = str(spec.get("install_dir_rel") or "").strip() or None
    # Note: forge_relpath on some packs points to a manifest JSON rather than a directory.
    forge_base_rel: str | None = None
    if forge_rel and not forge_rel.lower().endswith(".json"):
        forge_base_rel = forge_rel

    res = resolve_asset_path(
        pack_id,
        forge_relpath=forge_base_rel,
        install_dir_rel=install_dir_rel,
        relpath=rel,
    )
    if res.get("resolved") and res.get("path") is not None:
        resolved_path = Path(res["path"]).resolve()
        if resolved_path.is_file():
            return resolved_path, str(res.get("source") or "runtime_cache")
    return None, "missing"


def resolve_pack_paths(pack_id: str) -> dict[str, Any]:
    """Resolve on-disk paths for a v2 pack (model GGUFs, mmproj, ONNX weights, or engine entrypoint)."""
    canon_id = resolve_pack_id(pack_id)
    spec = get_pack_spec(canon_id)
    pack_dir = pack_install_dir(canon_id)

    resolved_files: dict[str, str] = {}
    sources_seen: list[str] = []
    gguf_path: str | None = None
    mmproj_path: str | None = None

    manifest_files = spec.get("files") or []
    for entry in manifest_files:
        rel = str(entry.get("relative_path") or "").strip()
        if not rel:
            continue
        hit_path, src = _resolve_pack_file(
            pack_id=canon_id,
            spec=spec,
            pack_dir=pack_dir,
            rel=rel,
        )
        if hit_path is not None:
            hit_str = str(hit_path)
            resolved_files[rel] = hit_str
            sources_seen.append(src)
            low = rel.lower()
            if low.endswith(".gguf"):
                if "mmproj" in low:
                    if mmproj_path is None:
                        mmproj_path = hit_str
                elif gguf_path is None:
                    gguf_path = hit_str

    if not manifest_files:
        detected = detect_local_pack_artifacts(canon_id)
        if detected.get("pack_dir"):
            pack_dir = Path(detected["pack_dir"])
        for k, v in (detected.get("artifacts") or {}).items():
            resolved_files[k] = v
        if detected.get("installed"):
            sources_seen.append("runtime_cache")

    entrypoint_path: str | None = None
    entrypoint_rel = str(spec.get("entrypoint_rel") or "").strip()
    if entrypoint_rel:
        hit_entry, src = _resolve_pack_file(
            pack_id=canon_id,
            spec=spec,
            pack_dir=pack_dir,
            rel=entrypoint_rel,
        )
        if hit_entry is not None:
            entrypoint_path = str(hit_entry)
            sources_seen.append(src)

    overall_source = sources_seen[0] if sources_seen else "missing"
    return {
        "pack_id": canon_id,
        "asset_domain": normalize_asset_domain(str(spec.get("asset_domain") or "")),
        "engine": str(spec.get("engine") or ""),
        "model_alias": spec.get("model_alias"),
        "mutex_group": spec.get("mutex_group"),
        "requires_packs": list(spec.get("requires_packs") or []),
        "recommended_args": list(spec.get("recommended_args") or []),
        "install_dir": str(pack_dir),
        "entrypoint_rel": entrypoint_rel or None,
        "entrypoint_path": entrypoint_path,
        "files": resolved_files,
        "gguf_path": gguf_path,
        "mmproj_path": mmproj_path,
        "ready": is_local_voice_pack_ready(canon_id),
        "source": overall_source,
    }


async def install_pack(pack_id: str) -> dict[str, Any]:
    """Start (or return status of) a background pack install."""
    return await start_local_pack_install_v2(pack_id)


async def cancel_pack(pack_id: str) -> dict[str, Any]:
    """Cancel an active pack install."""
    return await cancel_local_pack_install_v2(pack_id)


async def uninstall_pack(pack_id: str) -> dict[str, Any]:
    """Run domain unload hooks and remove pack directory safely."""
    return await uninstall_local_pack_v2(pack_id)


def verify_pack(pack_id: str) -> tuple[bool, str | None]:
    """Verify integrity of *pack_id* on disk."""
    return verify_local_voice_pack(pack_id)


def is_pack_ready(pack_id: str) -> bool:
    """Return True if *pack_id* is verified and ready on disk."""
    return is_local_voice_pack_ready(pack_id)


__all__ = [
    "DOMAIN_ALIASES",
    "PACK_ID_ALIASES",
    "cancel_pack",
    "detect_local_pack_artifacts",
    "get_pack_v2",
    "install_pack",
    "is_pack_ready",
    "list_packs_v2",
    "normalize_asset_domain",
    "register_pack_unload_hook",
    "resolve_pack_id",
    "resolve_pack_paths",
    "uninstall_pack",
    "unregister_pack_unload_hook",
    "verify_pack",
]
