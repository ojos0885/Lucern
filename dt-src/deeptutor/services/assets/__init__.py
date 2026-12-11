"""Unified v2 local asset pack management services."""

from __future__ import annotations

from deeptutor.services.assets.pack_manager import (
    DOMAIN_ALIASES,
    cancel_pack,
    get_pack_v2,
    install_pack,
    is_pack_ready,
    list_packs_v2,
    normalize_asset_domain,
    register_pack_unload_hook,
    resolve_pack_paths,
    uninstall_pack,
    unregister_pack_unload_hook,
    verify_pack,
)

__all__ = [
    "DOMAIN_ALIASES",
    "cancel_pack",
    "get_pack_v2",
    "install_pack",
    "is_pack_ready",
    "list_packs_v2",
    "normalize_asset_domain",
    "register_pack_unload_hook",
    "resolve_pack_paths",
    "uninstall_pack",
    "unregister_pack_unload_hook",
    "verify_pack",
]
