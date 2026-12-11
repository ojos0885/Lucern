"""Compatibility view of turn capabilities backed by CapabilityCatalog."""

from __future__ import annotations

from collections.abc import Iterator
import importlib
import inspect
import logging
from typing import Any

from pydantic import BaseModel

from deeptutor.core.capability_protocol import TurnCapability
from deeptutor.i18n.metadata_i18n import capability_description_i18n
from deeptutor.modules.catalog import contribution_enabled
from deeptutor.runtime.bootstrap.builtin_capabilities import BUILTIN_CAPABILITY_SPECS
from deeptutor.runtime.capability_catalog import (
    CapabilityCatalog,
    CapabilityCatalogEntry,
    EmptyConfig,
    get_capability_catalog,
)
from deeptutor.runtime.request_contracts import CAPABILITY_CONFIG_MODELS

logger = logging.getLogger(__name__)



def _import_capability_class(path: str) -> type[TurnCapability]:
    module_path, class_name = path.rsplit(":", 1)
    module = importlib.import_module(module_path)
    return getattr(module, class_name)


def _turn_factory(loaded: object) -> tuple[TurnCapability, type[TurnCapability]] | None:
    obj: Any = loaded
    if inspect.isclass(obj):
        instance = obj()
        factory = obj
    elif callable(obj) and not isinstance(obj, TurnCapability):
        produced = obj()
        if inspect.isclass(produced):
            instance = produced()
            factory = produced
        else:
            instance = produced
            factory = obj
    else:
        instance = obj
        factory = type(obj)
    if not isinstance(instance, TurnCapability):
        return None
    return instance, factory


class CapabilityRegistry:
    """Legacy turn-only registry facade; every ``get`` creates an instance."""

    def __init__(self, catalog: CapabilityCatalog | None = None) -> None:
        self.catalog = catalog if catalog is not None else CapabilityCatalog()

    def register(
        self,
        capability: TurnCapability | type[TurnCapability] | Any,
        *,
        config_model: type[BaseModel] | None = None,
    ) -> None:
        resolved = _turn_factory(capability)
        if resolved is None:
            raise TypeError("Expected a TurnCapability class, factory, or instance")
        instance, factory = resolved
        model = config_model or CAPABILITY_CONFIG_MODELS.get(instance.name, EmptyConfig)
        self.catalog.register(
            name=instance.name,
            kind="turn",
            manifest=instance.manifest,
            factory=factory,
            config_model=model,
            replace=True,
        )
        logger.debug("Registered turn capability factory: %s", instance.name)

    def load_builtins(self) -> None:
        for name, spec in BUILTIN_CAPABILITY_SPECS.items():
            if not contribution_enabled("capabilities", name):
                continue
            if self.catalog.get("turn", name) is not None:
                continue
            class_path = spec.class_path

            def _factory(path: str = class_path) -> TurnCapability:
                return _import_capability_class(path)()

            self.catalog.register(
                name=name,
                kind="turn",
                manifest=spec.manifest,
                factory=_factory,
                config_model=CAPABILITY_CONFIG_MODELS[name],
            )
            logger.debug("Registered lazy built-in turn capability: %s", name)

    def get(self, name: str) -> TurnCapability | None:
        if not contribution_enabled("capabilities", name):
            return None
        entry = self.catalog.get("turn", name)
        if entry is not None and not getattr(entry.factory, "_plugin_allowed", lambda: True)():
            return None
        capability = self.catalog.create("turn", name)
        return capability if isinstance(capability, TurnCapability) else None

    def list_capabilities(self) -> list[str]:
        return [manifest["name"] for manifest in self.get_manifests()]

    def _available_turn_entries(self) -> Iterator[CapabilityCatalogEntry]:
        return (
            entry for entry in self.catalog.entries("turn")
            if contribution_enabled("capabilities", entry.name)
            and getattr(entry.factory, "_plugin_allowed", lambda: True)()
        )

    def referenced_tools(self) -> set[str]:
        # Worker extensions declare only an ID and type. Tool references belong
        # to the in-process turn manifests, validated before requests are served.
        return {
            name for entry in self._available_turn_entries() for name in entry.manifest.tools_used
        }

    def get_manifests(self) -> list[dict[str, Any]]:
        manifests = [
            {
                "name": entry.name,
                "kind": entry.kind,
                "description": entry.manifest.description,
                "description_i18n": capability_description_i18n(
                    entry.name,
                    entry.manifest.description,
                ),
                "stages": entry.manifest.stages,
                "tools_used": entry.manifest.tools_used,
                "cli_aliases": entry.manifest.cli_aliases,
                "request_schema": entry.config_model.model_json_schema(mode="validation"),
                "config_defaults": entry.manifest.config_defaults,
            }
            for entry in self._available_turn_entries()
        ]
        return manifests


_default_registry: CapabilityRegistry | None = None


def get_capability_registry() -> CapabilityRegistry:
    global _default_registry
    catalog = get_capability_catalog()
    if _default_registry is None or _default_registry.catalog is not catalog:
        _default_registry = CapabilityRegistry(catalog)
        _default_registry.load_builtins()
    return _default_registry


__all__ = [
    "CapabilityRegistry",
    "get_capability_registry",
]
