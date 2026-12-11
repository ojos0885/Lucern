"""Offline deterministic Visualizer Kit v2 HTML templates facade for M8-STEM.

Thin compatibility facade delegating lazily to `deeptutor.learning.atlas.kit_v2`.
Every template renders a self-contained HTML5 document declaring
`<html lang="zh-CN" data-register="...">` and `<figure class="ve-steps" data-start="1">`
with zero external CDN requests, zero `eval()` / `new Function()`, and full compliance
with Visualizer Kit v2's 4 zero-token rules.

Runtime alias discipline (Patch #4):
  `engine == "html_kit_v2"` MUST always resolve to `visualizer_id == "html"`.
  Never register an 11th visualizer ID.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

from .kit_v2.registry import (
    EXTRA_15_TEMPLATE_IDS,
    FIRST_64_TEMPLATE_IDS,
    G6_12_TEMPLATE_IDS,
    KIT_V2_TEMPLATE_IDS,
    TEMPLATE_BUILDERS,
    U_PROB_G2_TEMPLATE_IDS,
    render_visualizer_template,
    resolve_visualizer_id,
)
from .kit_v2.shell import (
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


def has_geom_scene(scene_id: str) -> bool:
    """Thin lazy wrapper delegating to ``kit_v2.registry.has_geom_scene``."""
    from .kit_v2.registry import has_geom_scene as _has_geom_scene

    return _has_geom_scene(scene_id)


def render_geom_scene_by_id(
    scene_id: str,
    overrides: Mapping[str, Any] | None = None,
    *,
    kc_id: str | None = None,
    lang: str = "zh",
) -> str:
    """Thin lazy wrapper delegating to ``kit_v2.registry.render_geom_scene_by_id``."""
    from .kit_v2.registry import render_geom_scene_by_id as _render_geom_scene_by_id

    return _render_geom_scene_by_id(scene_id, overrides, kc_id=kc_id, lang=lang)


__all__ = [
    "G6_12_TEMPLATE_IDS",
    "KIT_V2_TEMPLATE_IDS",
    "TEMPLATE_BUILDERS",
    "has_geom_scene",
    "render_geom_scene_by_id",
    "render_visualizer_template",
    "resolve_visualizer_id",
]
