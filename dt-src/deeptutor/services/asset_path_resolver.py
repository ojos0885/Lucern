"""Headless asset path resolver for Tier-1/2/3 packs and forge direct mounts.

Priority order:
1. ``$LUCERN_DEV_FORGE_ROOT/<forge_relpath>`` read-only direct mount (0 copy, 0 network).
1.5. Configured ``model_cache`` root (``$LUCERN_MODEL_CACHE_DIR`` or
     ``system.json["storage"]["model_cache_dir"]``).
2. ``<runtime_home>/<install_dir_rel>`` (``get_runtime_data_root()`` /
   ``get_admin_path_service().workspace_root`` / ``%LOCALAPPDATA%\\Lucern\\workspace\\data``
   / ``%LOCALAPPDATA%\\Lucern``).
3. Structured miss ``{"resolved": False, "source": "missing", ...}``.

This module is strictly headless: 0 imports of ``fastapi``, ``deeptutor.api``,
or ``electron``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
from typing import Any

FORGE_ROOT_ENV = "LUCERN_DEV_FORGE_ROOT"
MODEL_CACHE_DIR_ENV = "LUCERN_MODEL_CACHE_DIR"
_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")


def validate_safe_relpath(raw_path: str, *, field_name: str = "relpath") -> Path:
    """Validate that *raw_path* is a safe relative path without traversal or drive escapes."""
    text = str(raw_path or "")
    if "\x00" in text:
        raise ValueError(f"Unsafe {field_name}: null byte not allowed.")
    stripped = text.strip()
    if not stripped:
        raise ValueError(f"Empty {field_name} is not allowed.")
    if stripped.startswith(("/", "\\")) or _WINDOWS_DRIVE_RE.match(stripped):
        raise ValueError(f"Unsafe {field_name}: absolute path or drive prefix not allowed ({raw_path!r}).")
    if PurePosixPath(stripped).is_absolute() or PureWindowsPath(stripped).is_absolute():
        raise ValueError(f"Unsafe {field_name}: absolute path not allowed ({raw_path!r}).")

    parts = [part for part in re.split(r"[\\/]+", stripped) if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise ValueError(f"Unsafe {field_name}: path traversal '..' not allowed ({raw_path!r}).")
    return Path(*parts)


def _is_readable_target(candidate: Path) -> bool:
    if candidate.is_file():
        return os.access(candidate, os.R_OK)
    if candidate.is_dir():
        try:
            return any(candidate.iterdir())
        except OSError:
            return False
    return False


def _candidate_runtime_homes(runtime_home: str | Path | None) -> list[Path]:
    if runtime_home is not None:
        return [Path(runtime_home).expanduser().resolve()]

    candidates: list[Path] = []
    seen: set[Path] = set()

    def _add(p: Path | None) -> None:
        if p is None:
            return
        try:
            resolved = p.expanduser().resolve()
        except OSError:
            return
        if resolved not in seen:
            seen.add(resolved)
            candidates.append(resolved)

    try:
        from deeptutor.runtime.home import get_runtime_data_root

        _add(get_runtime_data_root())
    except Exception:
        pass

    try:
        from deeptutor.multi_user.paths import get_admin_path_service

        _add(get_admin_path_service().workspace_root)
    except Exception:
        pass

    local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
    if local_appdata:
        _add(Path(local_appdata) / "Lucern" / "workspace" / "data")
        _add(Path(local_appdata) / "Lucern")

    return candidates


def _read_system_model_cache_dir(system_json_path: Path) -> Path | None:
    try:
        if not system_json_path.is_file():
            return None
        raw_doc = json.loads(system_json_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw_doc, dict):
        return None
    storage = raw_doc.get("storage")
    if not isinstance(storage, dict):
        return None
    raw_dir = storage.get("model_cache_dir")
    if not isinstance(raw_dir, str):
        return None
    cleaned = raw_dir.strip()
    if not cleaned or "\x00" in cleaned:
        return None
    try:
        return Path(cleaned).expanduser().resolve()
    except OSError:
        return None


def _candidate_model_cache_roots(runtime_home: str | Path | None = None) -> list[Path]:
    """Return Priority 1.5 candidate ``model_cache`` roots from env and ``system.json``."""
    candidates: list[Path] = []
    seen: set[Path] = set()

    def _add(p: Path | None) -> None:
        if p is None:
            return
        try:
            resolved = p.expanduser().resolve()
        except OSError:
            return
        if resolved not in seen:
            seen.add(resolved)
            candidates.append(resolved)

    env_dir = os.environ.get(MODEL_CACHE_DIR_ENV, "").strip()
    if env_dir and "\x00" not in env_dir:
        _add(Path(env_dir))

    settings_paths: list[Path] = []
    if runtime_home is not None:
        try:
            rh = Path(runtime_home).expanduser().resolve()
            settings_paths.append(rh / "user" / "settings" / "system.json")
        except OSError:
            pass
    else:
        try:
            from deeptutor.services.path_service import get_path_service

            settings_paths.append(get_path_service().get_settings_dir() / "system.json")
        except Exception:
            pass
        try:
            from deeptutor.runtime.home import get_runtime_data_root

            settings_paths.append(get_runtime_data_root() / "user" / "settings" / "system.json")
        except Exception:
            pass
        try:
            from deeptutor.multi_user.paths import get_admin_path_service

            settings_paths.append(
                get_admin_path_service().workspace_root / "user" / "settings" / "system.json"
            )
        except Exception:
            pass
        local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
        if local_appdata:
            settings_paths.append(
                Path(local_appdata) / "Lucern" / "workspace" / "data" / "user" / "settings" / "system.json"
            )
            settings_paths.append(
                Path(local_appdata) / "Lucern" / "user" / "settings" / "system.json"
            )

    seen_settings: set[Path] = set()
    for sp in settings_paths:
        try:
            resolved_sp = sp.expanduser().resolve()
        except OSError:
            continue
        if resolved_sp in seen_settings:
            continue
        seen_settings.add(resolved_sp)
        _add(_read_system_model_cache_dir(resolved_sp))

    return candidates


def get_active_model_cache_root(runtime_home: str | Path | None = None) -> Path:
    """Return the primary ``model_cache`` root for installing or locating packs."""
    roots = _candidate_model_cache_roots(runtime_home)
    if roots:
        return roots[0]
    homes = _candidate_runtime_homes(runtime_home)
    if homes:
        return homes[0] / "model_cache"
    return Path.cwd().resolve() / "data" / "model_cache"


def resolve_asset_path(
    install_pack_id: str,
    forge_relpath: str | None = None,
    install_dir_rel: str | None = None,
    relpath: str | None = None,
    *,
    runtime_home: str | Path | None = None,
    download_hint: str | None = None,
) -> dict[str, Any]:
    """Resolve an asset across Forge direct mount -> Runtime cache -> Structured miss."""
    clean_pack_id = str(install_pack_id or "").strip()

    safe_forge_rel = (
        validate_safe_relpath(forge_relpath, field_name="forge_relpath")
        if forge_relpath is not None and str(forge_relpath).strip() != ""
        else None
    )
    safe_install_rel = (
        validate_safe_relpath(install_dir_rel, field_name="install_dir_rel")
        if install_dir_rel is not None and str(install_dir_rel).strip() != ""
        else None
    )
    safe_rel = (
        validate_safe_relpath(relpath, field_name="relpath")
        if relpath is not None and str(relpath).strip() != ""
        else None
    )

    # Also reject explicitly whitespace-only or traversal strings passed non-None
    if forge_relpath is not None and str(forge_relpath) != "" and safe_forge_rel is None:
        validate_safe_relpath(forge_relpath, field_name="forge_relpath")
    if install_dir_rel is not None and str(install_dir_rel) != "" and safe_install_rel is None:
        validate_safe_relpath(install_dir_rel, field_name="install_dir_rel")
    if relpath is not None and str(relpath) != "" and safe_rel is None:
        validate_safe_relpath(relpath, field_name="relpath")

    # Priority 1: $LUCERN_DEV_FORGE_ROOT/<forge_relpath> read-only direct mount
    forge_root_raw = os.environ.get(FORGE_ROOT_ENV, "").strip()
    if forge_root_raw and safe_forge_rel is not None:
        forge_base = Path(forge_root_raw).expanduser().resolve()
        if forge_base.exists():
            candidate = forge_base / safe_forge_rel
            if safe_rel is not None:
                candidate = candidate / safe_rel
            resolved_candidate = candidate.resolve()
            if not resolved_candidate.is_relative_to(forge_base):
                raise ValueError(
                    f"Resolved forge path escapes LUCERN_DEV_FORGE_ROOT: {resolved_candidate}"
                )
            if _is_readable_target(resolved_candidate):
                return {
                    "resolved": True,
                    "source": "forge_direct_mount",
                    "path": resolved_candidate,
                    "readonly": True,
                    "copy_performed": False,
                    "install_pack_id": clean_pack_id,
                    "download_hint": None,
                }

    # Priority 1.5: Configured model_cache roots ($LUCERN_MODEL_CACHE_DIR / system.json)
    if safe_install_rel is not None:
        if safe_install_rel.parts[0].lower() == "model_cache":
            sub_rel = Path(*safe_install_rel.parts[1:]) if len(safe_install_rel.parts) > 1 else None
            rel_variants: list[Path | None] = [sub_rel, safe_install_rel]
        else:
            rel_variants = [safe_install_rel]

        for cache_root in _candidate_model_cache_roots(runtime_home):
            if not cache_root.exists():
                continue
            for rel_variant in rel_variants:
                candidate = cache_root if rel_variant is None else (cache_root / rel_variant)
                if safe_rel is not None:
                    candidate = candidate / safe_rel
                resolved_candidate = candidate.resolve()
                if not resolved_candidate.is_relative_to(cache_root):
                    raise ValueError(
                        f"Resolved model_cache path escapes root: {resolved_candidate}"
                    )
                if _is_readable_target(resolved_candidate):
                    return {
                        "resolved": True,
                        "source": "model_cache",
                        "path": resolved_candidate,
                        "readonly": False,
                        "copy_performed": False,
                        "install_pack_id": clean_pack_id,
                        "download_hint": None,
                    }

    # Priority 2: <runtime_home>/<install_dir_rel>
    if safe_install_rel is not None:
        for base in _candidate_runtime_homes(runtime_home):
            if not base.exists():
                continue
            candidate = base / safe_install_rel
            if safe_rel is not None:
                candidate = candidate / safe_rel
            resolved_candidate = candidate.resolve()
            if not resolved_candidate.is_relative_to(base):
                raise ValueError(
                    f"Resolved runtime cache path escapes runtime_home: {resolved_candidate}"
                )
            if _is_readable_target(resolved_candidate):
                return {
                    "resolved": True,
                    "source": "runtime_cache",
                    "path": resolved_candidate,
                    "readonly": False,
                    "copy_performed": False,
                    "install_pack_id": clean_pack_id,
                    "download_hint": None,
                }

    # Priority 3: Structured miss
    hint = (
        str(download_hint).strip()
        if download_hint and str(download_hint).strip()
        else (
            f"Install pack '{clean_pack_id}' into runtime cache "
            f"({install_dir_rel or 'model_cache'}) or mount {FORGE_ROOT_ENV}."
        )
    )
    return {
        "resolved": False,
        "source": "missing",
        "path": None,
        "readonly": False,
        "copy_performed": False,
        "install_pack_id": clean_pack_id,
        "download_hint": hint,
    }


__all__ = [
    "FORGE_ROOT_ENV",
    "MODEL_CACHE_DIR_ENV",
    "_candidate_model_cache_roots",
    "_candidate_runtime_homes",
    "get_active_model_cache_root",
    "resolve_asset_path",
    "validate_safe_relpath",
]
