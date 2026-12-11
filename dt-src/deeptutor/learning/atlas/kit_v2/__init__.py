"""Offline deterministic Visualizer Kit v2 package (PEP 562 lazy exports)."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .param_schemas import (
        DECORATIVE_KEYS,
        PARAM_SCHEMAS,
        ParamSpec,
        clamp_and_validate_params,
        validate_params_strict,
    )
    from .registry import (
        EXTRA_15_TEMPLATE_IDS,
        FIRST_64_TEMPLATE_IDS,
        KIT_V2_TEMPLATE_IDS,
        TEMPLATE_BUILDERS,
        U_PROB_G2_TEMPLATE_IDS,
        render_visualizer_template,
        resolve_visualizer_id,
    )
    from .shell import (
        _BRIDGE_JS,
        _JS_SEG_HELPER,
        _SHARED_CSS,
        _THEME_VARS_DARK,
        _THEME_VARS_LIGHT,
        _defs_4layer,
        _defs_4layer_extra,
        _doc,
        _js_str,
        _parse_flag,
        _safe_float,
        _safe_int,
        _safe_str,
        _seg_group,
        _seg_group_extra,
        _slider,
    )

_EXPORT_MAP: dict[str, tuple[str, str]] = {
    # Registry
    "FIRST_64_TEMPLATE_IDS": (".registry", "FIRST_64_TEMPLATE_IDS"),
    "EXTRA_15_TEMPLATE_IDS": (".registry", "EXTRA_15_TEMPLATE_IDS"),
    "U_PROB_G2_TEMPLATE_IDS": (".registry", "U_PROB_G2_TEMPLATE_IDS"),
    "KIT_V2_TEMPLATE_IDS": (".registry", "KIT_V2_TEMPLATE_IDS"),
    "TEMPLATE_BUILDERS": (".registry", "TEMPLATE_BUILDERS"),
    "render_visualizer_template": (".registry", "render_visualizer_template"),
    "resolve_visualizer_id": (".registry", "resolve_visualizer_id"),
    # Param schemas
    "ParamSpec": (".param_schemas", "ParamSpec"),
    "PARAM_SCHEMAS": (".param_schemas", "PARAM_SCHEMAS"),
    "DECORATIVE_KEYS": (".param_schemas", "DECORATIVE_KEYS"),
    "validate_params_strict": (".param_schemas", "validate_params_strict"),
    "clamp_and_validate_params": (".param_schemas", "clamp_and_validate_params"),
    # Shell helpers
    "_THEME_VARS_LIGHT": (".shell", "_THEME_VARS_LIGHT"),
    "_THEME_VARS_DARK": (".shell", "_THEME_VARS_DARK"),
    "_SHARED_CSS": (".shell", "_SHARED_CSS"),
    "_BRIDGE_JS": (".shell", "_BRIDGE_JS"),
    "_JS_SEG_HELPER": (".shell", "_JS_SEG_HELPER"),
    "_defs_4layer": (".shell", "_defs_4layer"),
    "_defs_4layer_extra": (".shell", "_defs_4layer_extra"),
    "_doc": (".shell", "_doc"),
    "_js_str": (".shell", "_js_str"),
    "_parse_flag": (".shell", "_parse_flag"),
    "_safe_float": (".shell", "_safe_float"),
    "_safe_int": (".shell", "_safe_int"),
    "_safe_str": (".shell", "_safe_str"),
    "_seg_group": (".shell", "_seg_group"),
    "_seg_group_extra": (".shell", "_seg_group_extra"),
    "_slider": (".shell", "_slider"),
}

__all__ = [
    "DECORATIVE_KEYS",
    "EXTRA_15_TEMPLATE_IDS",
    "FIRST_64_TEMPLATE_IDS",
    "KIT_V2_TEMPLATE_IDS",
    "PARAM_SCHEMAS",
    "ParamSpec",
    "TEMPLATE_BUILDERS",
    "U_PROB_G2_TEMPLATE_IDS",
    "clamp_and_validate_params",
    "render_visualizer_template",
    "resolve_visualizer_id",
    "validate_params_strict",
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
