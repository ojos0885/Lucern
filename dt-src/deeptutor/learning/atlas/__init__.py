"""10-subject STEM Mastery Atlas offline package (v1 and split v2)."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .bridge_resolver import (
        check_bridge_topology,
        resolve_all_bridges,
        resolve_bridge_edge,
    )
    from .diagnostic_templates import (
        DiagnosticItem,
        render_diagnostic_item,
        render_worked_example_ladder,
    )
    from .html_templates import (
        KIT_V2_TEMPLATE_IDS,
        TEMPLATE_BUILDERS,
        render_visualizer_template,
        resolve_visualizer_id,
    )
    from .loader import (
        AtlasKcSpec,
        AtlasModuleSpec,
        AtlasRegistry,
        SubjectSpec,
        get_atlas_registry,
    )
    from .quality_gate import run_quality_gate
    from .validator import validate_atlas, validate_v2_atlas

    resolve_cross_subject_bridge = resolve_bridge_edge

_EXPORT_MAP: dict[str, tuple[str, str]] = {
    "AtlasKcSpec": (".loader", "AtlasKcSpec"),
    "AtlasModuleSpec": (".loader", "AtlasModuleSpec"),
    "AtlasRegistry": (".loader", "AtlasRegistry"),
    "DiagnosticItem": (".diagnostic_templates", "DiagnosticItem"),
    "KIT_V2_TEMPLATE_IDS": (".html_templates", "KIT_V2_TEMPLATE_IDS"),
    "SubjectSpec": (".loader", "SubjectSpec"),
    "TEMPLATE_BUILDERS": (".html_templates", "TEMPLATE_BUILDERS"),
    "check_bridge_topology": (".bridge_resolver", "check_bridge_topology"),
    "get_atlas_registry": (".loader", "get_atlas_registry"),
    "render_diagnostic_item": (".diagnostic_templates", "render_diagnostic_item"),
    "render_visualizer_template": (".html_templates", "render_visualizer_template"),
    "render_worked_example_ladder": (".diagnostic_templates", "render_worked_example_ladder"),
    "resolve_all_bridges": (".bridge_resolver", "resolve_all_bridges"),
    "resolve_bridge_edge": (".bridge_resolver", "resolve_bridge_edge"),
    "resolve_cross_subject_bridge": (".bridge_resolver", "resolve_bridge_edge"),
    "resolve_visualizer_id": (".html_templates", "resolve_visualizer_id"),
    "run_quality_gate": (".quality_gate", "run_quality_gate"),
    "validate_atlas": (".validator", "validate_atlas"),
    "validate_v2_atlas": (".validator", "validate_v2_atlas"),
}

__all__ = [
    "AtlasKcSpec",
    "AtlasModuleSpec",
    "AtlasRegistry",
    "DiagnosticItem",
    "KIT_V2_TEMPLATE_IDS",
    "SubjectSpec",
    "TEMPLATE_BUILDERS",
    "check_bridge_topology",
    "get_atlas_registry",
    "render_diagnostic_item",
    "render_visualizer_template",
    "render_worked_example_ladder",
    "resolve_all_bridges",
    "resolve_bridge_edge",
    "resolve_cross_subject_bridge",
    "resolve_visualizer_id",
    "run_quality_gate",
    "validate_atlas",
    "validate_v2_atlas",
]


def __getattr__(name: str) -> Any:
    target = _EXPORT_MAP.get(name)
    if target is not None:
        mod_name, attr_name = target
        mod = importlib.import_module(mod_name, __name__)
        val = getattr(mod, attr_name)
        globals()[name] = val
        return val
    if name.startswith("__") and name.endswith("__"):
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    full_sub = f"{__name__}.{name}"
    try:
        return importlib.import_module(full_sub)
    except ModuleNotFoundError as exc:
        if exc.name == full_sub:
            raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from exc
        raise


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
