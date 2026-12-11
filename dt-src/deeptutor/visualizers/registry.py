"""Registry composition for core, bundled and per-user visualizer types."""

from __future__ import annotations

import json
import os

from .builtin import bundled_visualizers, core_visualizers
from .protocol import VisualizerPlugin, manifest_public_dict
from .store import VisualizerStore, VisualizerStoreError


class VisualizerRegistry:
    def __init__(self, *, store: VisualizerStore | None = None) -> None:
        self._catalog: dict[str, VisualizerPlugin] = {}
        self._installed: set[str] = set()
        self._enabled: set[str] = set()
        self.reload()

    def reload(self) -> None:
        plugins = (*core_visualizers(), *bundled_visualizers())
        self._catalog = {plugin.manifest.id: plugin for plugin in plugins}
        self._installed = set(self._catalog)
        self._enabled = set(self._catalog)

    def catalog(self) -> list[VisualizerPlugin]:
        return sorted(self._catalog.values(), key=lambda item: item.manifest.priority)

    def installed(self, *, include_disabled: bool = False) -> list[VisualizerPlugin]:
        ids = self._installed if include_disabled else self._enabled
        return [plugin for plugin in self.catalog() if plugin.manifest.id in ids]

    def agentic(self) -> list[VisualizerPlugin]:
        return [plugin for plugin in self.installed() if plugin.manifest.agentic]

    def get(self, visualizer_id: str, *, require_enabled: bool = True) -> VisualizerPlugin | None:
        plugin = self._catalog.get(str(visualizer_id or "").strip().lower())
        if plugin is None:
            return None
        if plugin.manifest.id not in self._installed:
            return None
        if require_enabled and plugin.manifest.id not in self._enabled:
            return None
        return plugin

    def public_catalog(self) -> list[dict[str, object]]:
        return [
            manifest_public_dict(
                plugin,
                installed=plugin.manifest.id in self._installed,
                enabled=plugin.manifest.id in self._enabled,
            )
            for plugin in self.catalog()
        ]

    def prompt_catalog(self, requested: str = "auto") -> str:
        plugins = self.agentic()
        if requested == "auto":
            if os.environ.get("LUCERN_OFFLINE_MODE", "").strip().lower() in {"1", "true", "yes"}:
                plugins = [p for p in plugins if p.manifest.id != "geogebra"]
        else:
            selected = self.get(requested)
            if selected is None or not selected.manifest.agentic:
                raise VisualizerStoreError(f"visualizer is unavailable: {requested}")
            plugins = [selected]
        blocks: list[str] = []
        for plugin in plugins:
            manifest = plugin.manifest
            schema = ""
            if manifest.payload_schema:
                schema = "\nPayload JSON Schema:\n" + json.dumps(
                    manifest.payload_schema, ensure_ascii=False, indent=2
                )
            blocks.append(
                f"### {manifest.id} — {manifest.display_name}\n"
                f"Use for: {manifest.description}\n"
                f"Payload format: {manifest.payload_format}{schema}\n"
                f"Rules:\n{manifest.prompt.strip()}"
            )
        return "\n\n".join(blocks)


def get_visualizer_registry() -> VisualizerRegistry:
    # Per-user paths are resolved by PathService/current-user context, so a
    # process singleton would leak one user's installed set into another's.
    return VisualizerRegistry()


__all__ = ["VisualizerRegistry", "get_visualizer_registry"]
