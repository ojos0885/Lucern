"""Pure-stdlib TypedDict definitions and recursive whitelist validator for ``lucern.geom.v1``.

Zero ``jsonschema`` or third-party imports. Validates:
- Top-level & nested whitelists (``additionalProperties: false`` semantics)
- 4-tier unknown-parameter & abstract extensions (``param.role``, ``param.witness_init``,
  ``display``, ``readouts[].mask_unknown``, ``branches[]``, ``witness_family[]``, ``break_premise[]``)
- Hard zero-mastery-mutation lock (``challenge.mutates_mastery is False``)
- Text hygiene (0 raw ``$`` and 0 ``https?://``)
- Safe scalar AST validation for all ``*_expr`` fields via ``geom_expr``
- DAG node reference existence & cycle detection via Kahn topological sort
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping
import math
import re
from typing import Any, Final, Literal, NotRequired, TypedDict

from .geom_expr import extract_expr_identifiers, validate_expr_ast

GeomEngineKind = Literal["euclid2d", "analytic2d", "spatial3d"]
SemanticTone = Literal["ink", "muted", "accent", "info", "ok", "warn", "risk"]
CompareOp = Literal["lt", "le", "gt", "ge", "eq", "ne"]
ParamRole = Literal["given", "free_symbolic", "unknown_target", "range_param"]
LabelMode = Literal["symbolic", "numeric", "hybrid"]

_SCENE_ID_RE = re.compile(r"^[a-z0-9_.:-]{2,96}$")
_PARAM_NAME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_]{0,23}$")
_NODE_ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,31}$")
_HTTP_URL_RE = re.compile(r"https?://", re.IGNORECASE)
_PT_COORD_RE = re.compile(r"^pt_([A-Za-z_][A-Za-z0-9_]{0,31})_[xyz]$")

VALID_ENGINES: Final[frozenset[str]] = frozenset({"euclid2d", "analytic2d", "spatial3d"})
VALID_REGISTERS: Final[frozenset[str]] = frozenset({"blueprint", "paper", "instrument", "editorial"})
VALID_LANGS: Final[frozenset[str]] = frozenset({"zh", "en", "bilingual"})
VALID_TONES: Final[frozenset[str]] = frozenset({"ink", "muted", "accent", "info", "ok", "warn", "risk"})
VALID_COMPARE_OPS: Final[frozenset[str]] = frozenset({"lt", "le", "gt", "ge", "eq", "ne"})
VALID_PARAM_KINDS: Final[frozenset[str]] = frozenset({"float", "int", "enum", "bool"})
VALID_PARAM_ROLES: Final[frozenset[str]] = frozenset({"given", "free_symbolic", "unknown_target", "range_param"})
VALID_LABEL_MODES: Final[frozenset[str]] = frozenset({"symbolic", "numeric", "hybrid"})
VALID_PROJECTIONS: Final[frozenset[str]] = frozenset({"oblique_cavalier", "ortho", "perspective"})
VALID_POLYHEDRON_PRESETS: Final[frozenset[str]] = frozenset({
    "cube", "rect_prism", "tetrahedron", "regular_pyramid", "triangular_prism", "octahedron",
    "nacl_cell", "cscl_cell", "bcc_cell", "fcc_cell", "diamond_cell",
    "vsepr_ch4", "vsepr_nh3", "vsepr_h2o", "custom",
})
VALID_SANDBOX_TOOLS: Final[frozenset[str]] = frozenset({"segment", "perp", "parallel", "midpoint", "measure"})

EUCLID2D_OPS: Final[frozenset[str]] = frozenset({
    "point_free", "point_expr", "point_on_line", "point_on_segment", "point_on_circle",
    "point_ratio", "midpoint", "foot_perp", "circumcenter", "incenter", "centroid",
    "orthocenter", "intersect_ll", "intersect_cl", "intersect_cc", "tangent_points",
    "transform_pt", "segment", "ray", "line", "circle", "arc", "sector", "polygon",
    "locus", "measure_dist", "measure_dot", "measure_angle_deg", "measure_line_angle_deg",
})

ANALYTIC2D_CORE_OPS: Final[frozenset[str]] = frozenset({
    "fn_explicit", "fn_implicit", "fn_parametric", "fn_polar", "conic_focus_directrix",
    "tangent_secant", "taylor_poly", "riemann_sum", "area_between", "slope_field",
    "dist_bar_balance", "heatmap_2d_slice",
})

ANALYTIC2D_HELPER_OPS: Final[frozenset[str]] = frozenset({
    "point_free", "point_expr", "point_on_line", "point_on_segment", "point_on_circle",
    "point_ratio", "midpoint", "foot_perp", "circumcenter", "incenter", "centroid",
    "orthocenter", "intersect_ll", "intersect_cl", "intersect_cc", "tangent_points",
    "transform_pt", "segment", "ray", "line", "circle", "arc", "sector", "polygon",
    "locus", "measure_dist", "measure_dot", "measure_angle_deg", "measure_line_angle_deg",
})

ANALYTIC2D_OPS: Final[frozenset[str]] = ANALYTIC2D_CORE_OPS | ANALYTIC2D_HELPER_OPS

SPATIAL3D_OPS: Final[frozenset[str]] = frozenset({
    "point3_free", "point3_expr", "point3_on_edge", "polyhedron", "segment3", "polygon3",
    "sphere", "cylinder_cone", "plane_3pt", "section_poly", "unfold_net", "surface_3d",
    "vector3", "helix3", "measure_poly3", "measure_dist3", "measure_angle3_deg",
})

_TOP_LEVEL_KEYS: Final[frozenset[str]] = frozenset({
    "schema_version", "scene_id", "engine", "register", "lang", "title_zh", "title_en",
    "subtitle_zh", "subtitle_en", "byrne_palette", "viewport", "params", "nodes",
    "marks", "auxiliary_steps", "readouts", "presets", "step_keyframes", "sandbox_tools",
    "challenge", "invariants", "display", "branches", "witness_family", "break_premise",
})
_VIEWPORT_KEYS: Final[frozenset[str]] = frozenset({
    "width", "height", "bounds", "padding_px", "show_grid", "show_axes", "projection", "camera", "world_box",
})
_PARAM_KEYS: Final[frozenset[str]] = frozenset({
    "name", "label_zh", "label_en", "kind", "initial", "min", "max", "step",
    "options", "snap_targets", "unit", "role", "witness_init",
})
_DISPLAY_KEYS: Final[frozenset[str]] = frozenset({
    "label_mode", "hide_axes_ticks", "is_intuition_diagram", "proof_bridge_zh", "proof_bridge_en",
})
_READOUT_KEYS: Final[frozenset[str]] = frozenset({
    "id", "label_zh", "label_en", "expr", "precision", "unit", "fallback_zh",
    "skip_if_undefined", "byrne_ref", "tone", "mask_unknown",
})


class ParamSpecDict(TypedDict):
    name: str
    label_zh: str
    kind: Literal["float", "int", "enum", "bool"]
    initial: float | int | str | bool
    label_en: NotRequired[str]
    min: NotRequired[float]
    max: NotRequired[float]
    step: NotRequired[float]
    options: NotRequired[list[dict[str, str]]]
    snap_targets: NotRequired[list[float]]
    unit: NotRequired[str]
    role: NotRequired[ParamRole]
    witness_init: NotRequired[float | int | str | bool]


class DisplayDict(TypedDict):
    label_mode: LabelMode
    hide_axes_ticks: NotRequired[bool]
    is_intuition_diagram: NotRequired[bool]
    proof_bridge_zh: NotRequired[str]
    proof_bridge_en: NotRequired[str]


class GeomNodeDict(TypedDict, total=False):
    id: str
    op: str
    label: str
    hidden: bool
    tone: SemanticTone
    stroke_w: float
    dashed: bool
    fill_alpha: float
    byrne_ref: str


class ChallengeDict(TypedDict):
    prompt_zh: str
    lhs_expr: str
    op: CompareOp
    rhs_expr: str
    hint_zh: str
    success_zh: str
    mutates_mastery: Literal[False]
    prompt_en: NotRequired[str]
    tol: NotRequired[float]


class LucernGeomSceneV1Dict(TypedDict):
    schema_version: Literal["lucern.geom.v1"]
    scene_id: str
    engine: GeomEngineKind
    title_zh: str
    viewport: dict[str, Any]
    params: list[ParamSpecDict]
    nodes: list[GeomNodeDict]
    register: NotRequired[Literal["blueprint", "paper", "instrument", "editorial"]]
    lang: NotRequired[Literal["zh", "en", "bilingual"]]
    title_en: NotRequired[str]
    subtitle_zh: NotRequired[str]
    subtitle_en: NotRequired[str]
    byrne_palette: NotRequired[dict[str, SemanticTone]]
    marks: NotRequired[list[dict[str, Any]]]
    auxiliary_steps: NotRequired[list[dict[str, Any]]]
    readouts: NotRequired[list[dict[str, Any]]]
    presets: NotRequired[list[dict[str, Any]]]
    step_keyframes: NotRequired[list[dict[str, Any]]]
    sandbox_tools: NotRequired[list[Literal["segment", "perp", "parallel", "midpoint", "measure"]]]
    challenge: NotRequired[ChallengeDict]
    invariants: NotRequired[list[dict[str, Any]]]
    display: NotRequired[DisplayDict]
    branches: NotRequired[list[dict[str, Any]]]
    witness_family: NotRequired[list[dict[str, Any]]]
    break_premise: NotRequired[list[dict[str, Any]]]


def _is_finite_num(val: Any) -> bool:
    return not isinstance(val, bool) and isinstance(val, (int, float)) and math.isfinite(float(val))


def _is_strict_int(val: Any) -> bool:
    return type(val) is int


def _check_safe_text(val: Any, path: str, errors: list[str], *, required: bool = False, max_len: int = 400) -> None:
    if val is None:
        if required:
            errors.append(f"{path}: required text field missing")
        return
    if not isinstance(val, str):
        errors.append(f"{path}: expected str, got {type(val).__name__}")
        return
    stripped = val.strip()
    if required and not stripped:
        errors.append(f"{path}: text must be non-empty")
    if len(stripped) > max_len:
        errors.append(f"{path}: text length {len(stripped)} > {max_len}")
    if "$" in val:
        errors.append(f"{path}: raw '$' is forbidden")
    if _HTTP_URL_RE.search(val):
        errors.append(f"{path}: external URL 'http(s)://' is forbidden")


def _check_expr(val: Any, path: str, errors: list[str], *, required: bool = True) -> None:
    if val is None:
        if required:
            errors.append(f"{path}: required expression missing")
        return
    if not isinstance(val, str):
        errors.append(f"{path}: expression must be str, got {type(val).__name__}")
        return
    if "$" in val:
        errors.append(f"{path}: raw '$' is forbidden in expression")
        return
    for err in validate_expr_ast(val):
        errors.append(f"{path}: {err}")


def _check_unknown_keys(mapping: Mapping[str, Any], allowed: frozenset[str], path: str, errors: list[str]) -> None:
    for k in mapping:
        if not isinstance(k, str) or k not in allowed:
            errors.append(f"{path}: unknown key {k!r}")


def _validate_viewport(vp: Any, engine: str, errors: list[str]) -> None:
    if not isinstance(vp, Mapping):
        errors.append("viewport: must be a mapping")
        return
    _check_unknown_keys(vp, _VIEWPORT_KEYS, "viewport", errors)
    w, h = vp.get("width"), vp.get("height")
    if not _is_strict_int(w) or not (320 <= int(w) <= 1200):
        errors.append(f"viewport.width: must be int in [320, 1200], got {w!r}")
    if not _is_strict_int(h) or not (220 <= int(h) <= 900):
        errors.append(f"viewport.height: must be int in [220, 900], got {h!r}")
    if "bounds" in vp and vp["bounds"] is not None:
        b = vp["bounds"]
        if not isinstance(b, (list, tuple)) or len(b) != 4 or not all(_is_finite_num(x) for x in b):
            errors.append("viewport.bounds: must be [xmin, xmax, ymin, ymax] of 4 finite numbers")
        elif float(b[0]) >= float(b[1]) or float(b[2]) >= float(b[3]):
            errors.append("viewport.bounds: requires xmin < xmax and ymin < ymax")
    if "padding_px" in vp and vp["padding_px"] is not None:
        p = vp["padding_px"]
        if not _is_finite_num(p) or not (16.0 <= float(p) <= 96.0):
            errors.append(f"viewport.padding_px: must be finite number in [16, 96], got {p!r}")
    for flag in ("show_grid", "show_axes"):
        if flag in vp and vp[flag] is not None and not isinstance(vp[flag], bool):
            errors.append(f"viewport.{flag}: must be bool")
    if "projection" in vp and vp["projection"] is not None and vp["projection"] not in VALID_PROJECTIONS:
        errors.append(f"viewport.projection: invalid {vp['projection']!r}")
    if "camera" in vp and vp["camera"] is not None:
        cam = vp["camera"]
        if not isinstance(cam, Mapping):
            errors.append("viewport.camera: must be a mapping")
        else:
            _check_unknown_keys(cam, frozenset({"yaw_deg", "pitch_deg", "fov_deg", "distance"}), "viewport.camera", errors)
            for req in ("yaw_deg", "pitch_deg"):
                if not _is_finite_num(cam.get(req)):
                    errors.append(f"viewport.camera.{req}: must be finite number")
            for opt in ("fov_deg", "distance"):
                if opt in cam and cam[opt] is not None and not _is_finite_num(cam[opt]):
                    errors.append(f"viewport.camera.{opt}: must be finite number")
    if engine in ("euclid2d", "analytic2d") and vp.get("projection") is not None:
        errors.append(f"viewport.projection: not valid for 2D engine {engine!r}")
    if "world_box" in vp and vp["world_box"] is not None:
        wb = vp["world_box"]
        if isinstance(wb, (list, tuple)):
            if len(wb) != 6 or not all(_is_finite_num(x) for x in wb) or float(wb[0]) >= float(wb[1]) or float(wb[2]) >= float(wb[3]) or float(wb[4]) >= float(wb[5]):
                errors.append("viewport.world_box: must be 6 finite numbers [xmin,xmax,ymin,ymax,zmin,zmax] with min < max")
        elif not _is_finite_num(wb) or float(wb) <= 0.0:
            errors.append(f"viewport.world_box: must be positive number or 6-float box, got {wb!r}")


def _check_param_value(val: Any, kind: str, opts: set[str], min_v: Any, max_v: Any, path: str, errors: list[str]) -> None:
    if kind == "bool":
        if type(val) is not bool:
            errors.append(f"{path}: expected bool, got {type(val).__name__}")
    elif kind == "int":
        if not _is_strict_int(val):
            errors.append(f"{path}: expected int, got {type(val).__name__}")
        else:
            if _is_finite_num(min_v) and int(val) < float(min_v):
                errors.append(f"{path}: {val} < min {min_v}")
            if _is_finite_num(max_v) and int(val) > float(max_v):
                errors.append(f"{path}: {val} > max {max_v}")
    elif kind == "float":
        if not _is_finite_num(val):
            errors.append(f"{path}: expected finite float, got {val!r}")
        else:
            fv = float(val)
            if _is_finite_num(min_v) and fv < float(min_v):
                errors.append(f"{path}: {fv} < min {min_v}")
            if _is_finite_num(max_v) and fv > float(max_v):
                errors.append(f"{path}: {fv} > max {max_v}")
    elif kind == "enum":
        if not isinstance(val, str) or val not in opts:
            errors.append(f"{path}: {val!r} not in options {sorted(opts)}")


def _validate_params(params: Any, errors: list[str]) -> dict[str, dict[str, Any]]:
    param_map: dict[str, dict[str, Any]] = {}
    if not isinstance(params, list):
        errors.append("params: must be a list")
        return param_map
    if len(params) > 16:
        errors.append(f"params: length {len(params)} > 16")
    for idx, p in enumerate(params):
        path = f"params[{idx}]"
        if not isinstance(p, Mapping):
            errors.append(f"{path}: must be a mapping")
            continue
        _check_unknown_keys(p, _PARAM_KEYS, path, errors)
        name = p.get("name")
        if not isinstance(name, str) or not _PARAM_NAME_RE.fullmatch(name):
            errors.append(f"{path}.name: invalid identifier {name!r}")
        elif name in param_map:
            errors.append(f"{path}.name: duplicate param name {name!r}")
        else:
            param_map[name] = dict(p)

        _check_safe_text(p.get("label_zh"), f"{path}.label_zh", errors, required=True, max_len=80)
        _check_safe_text(p.get("label_en"), f"{path}.label_en", errors, max_len=80)
        _check_safe_text(p.get("unit"), f"{path}.unit", errors, max_len=24)

        kind = p.get("kind")
        if kind not in VALID_PARAM_KINDS:
            errors.append(f"{path}.kind: invalid {kind!r}")
            continue
        if "role" in p and p["role"] is not None and p["role"] not in VALID_PARAM_ROLES:
            errors.append(f"{path}.role: invalid {p['role']!r}")

        min_v, max_v, step_v = p.get("min"), p.get("max"), p.get("step")
        if min_v is not None and not _is_finite_num(min_v):
            errors.append(f"{path}.min: must be finite number")
        if max_v is not None and not _is_finite_num(max_v):
            errors.append(f"{path}.max: must be finite number")
        if _is_finite_num(min_v) and _is_finite_num(max_v) and float(min_v) > float(max_v):
            errors.append(f"{path}: min ({min_v}) > max ({max_v})")
        if step_v is not None and (not _is_finite_num(step_v) or float(step_v) <= 0.0):
            errors.append(f"{path}.step: must be positive finite number")

        opt_values: set[str] = set()
        if kind == "enum":
            opts = p.get("options")
            if not isinstance(opts, list) or not opts:
                errors.append(f"{path}.options: enum requires non-empty options list")
            else:
                for oi, opt in enumerate(opts):
                    if not isinstance(opt, Mapping):
                        errors.append(f"{path}.options[{oi}]: must be mapping")
                        continue
                    _check_unknown_keys(opt, frozenset({"value", "label_zh", "label_en"}), f"{path}.options[{oi}]", errors)
                    ov = opt.get("value")
                    if not isinstance(ov, str) or not ov:
                        errors.append(f"{path}.options[{oi}].value: must be non-empty str")
                    else:
                        _check_safe_text(ov, f"{path}.options[{oi}].value", errors, required=True, max_len=64)
                        opt_values.add(ov)
                    _check_safe_text(opt.get("label_zh"), f"{path}.options[{oi}].label_zh", errors, required=True, max_len=80)
                    _check_safe_text(opt.get("label_en"), f"{path}.options[{oi}].label_en", errors, max_len=80)

        if "initial" not in p:
            errors.append(f"{path}.initial: required")
        else:
            _check_param_value(p["initial"], kind, opt_values, min_v, max_v, f"{path}.initial", errors)
        if "witness_init" in p and p["witness_init"] is not None:
            _check_param_value(p["witness_init"], kind, opt_values, min_v, max_v, f"{path}.witness_init", errors)
        if "snap_targets" in p and p["snap_targets"] is not None:
            snaps = p["snap_targets"]
            if not isinstance(snaps, list) or not all(_is_finite_num(s) for s in snaps):
                errors.append(f"{path}.snap_targets: must be list of finite numbers")
    return param_map


_NODE_COMMON_KEYS: Final[frozenset[str]] = frozenset({
    "id", "op", "label", "hidden", "tone", "stroke_w", "dashed", "fill_alpha", "byrne_ref",
})

_NODE_OP_SPECS: Final[dict[str, tuple[tuple[str, ...], frozenset[str]]]] = {
    "point_free": (("x", "y"), frozenset({"x", "y", "draggable", "snap_grid"})),
    "point_expr": (("x", "y"), frozenset({"x", "y"})),
    "point_on_line": (("a", "b", "t_param"), frozenset({"a", "b", "t_param", "draggable"})),
    "point_on_segment": (("a", "b", "t_param"), frozenset({"a", "b", "t_param", "draggable"})),
    "point_on_circle": (("circle",), frozenset({"circle", "angle_param", "angle_deg_param", "draggable"})),
    "point_ratio": (("a", "b", "ratio_expr"), frozenset({"a", "b", "ratio_expr"})),
    "midpoint": (("a", "b"), frozenset({"a", "b"})),
    "foot_perp": (("p", "a", "b"), frozenset({"p", "a", "b"})),
    "circumcenter": (("a", "b", "c"), frozenset({"a", "b", "c"})),
    "incenter": (("a", "b", "c"), frozenset({"a", "b", "c"})),
    "centroid": (("a", "b", "c"), frozenset({"a", "b", "c"})),
    "orthocenter": (("a", "b", "c"), frozenset({"a", "b", "c"})),
    "intersect_ll": (("a", "b", "c", "d"), frozenset({"a", "b", "c", "d", "on_parallel"})),
    "intersect_cl": (("circle", "a", "b", "branch_lock"), frozenset({"circle", "a", "b", "branch_lock", "init_branch", "on_miss"})),
    "intersect_cc": (("c1", "c2", "branch_lock"), frozenset({"c1", "c2", "branch_lock", "init_branch", "on_miss"})),
    "tangent_points": (("circle", "from", "branch"), frozenset({"circle", "from", "branch", "on_inside"})),
    "transform_pt": (("kind", "src"), frozenset({"kind", "src", "center", "deg", "deg_expr", "a", "b", "dx_expr", "dy_expr", "scale_expr"})),
    "segment": (("a", "b"), frozenset({"a", "b"})),
    "ray": (("a", "b"), frozenset({"a", "b"})),
    "line": (("a", "b"), frozenset({"a", "b"})),
    "circle": (("center",), frozenset({"center", "radius_expr", "through"})),
    "arc": (("center", "a", "b"), frozenset({"center", "a", "b", "ccw"})),
    "sector": (("center", "a", "b"), frozenset({"center", "a", "b", "ccw"})),
    "polygon": (("pts",), frozenset({"pts"})),
    "locus": (("point", "driver_param"), frozenset({"point", "driver_param", "samples"})),
    "measure_dist": (("a", "b"), frozenset({"a", "b"})),
    "measure_dot": (("o", "a", "b"), frozenset({"o", "a", "b"})),
    "measure_angle_deg": (("a", "vertex", "c"), frozenset({"a", "vertex", "c"})),
    "measure_line_angle_deg": (("a", "b", "c", "d"), frozenset({"a", "b", "c", "d"})),
    "fn_explicit": (("expr",), frozenset({"expr", "var", "domain", "detect_asymptotes"})),
    "fn_implicit": (("expr",), frozenset({"expr", "grid"})),
    "fn_parametric": (("x_expr", "y_expr", "t_range"), frozenset({"x_expr", "y_expr", "t_range", "samples"})),
    "fn_polar": (("r_expr", "theta_range"), frozenset({"r_expr", "theta_range", "samples"})),
    "conic_focus_directrix": (("e_expr", "p_expr"), frozenset({"e_expr", "p_expr", "focus", "show_asymptotes", "orientation", "orientation_param"})),
    "tangent_secant": (("fn_id", "x0_expr"), frozenset({"fn_id", "x0_expr", "h_expr"})),
    "taylor_poly": (("fn_id", "x0_expr", "order_param"), frozenset({"fn_id", "x0_expr", "order_param"})),
    "riemann_sum": (("fn_id", "a_expr", "b_expr", "n_param", "rule"), frozenset({"fn_id", "a_expr", "b_expr", "n_param", "rule"})),
    "area_between": (("f_id", "a_expr", "b_expr"), frozenset({"f_id", "g_id", "a_expr", "b_expr"})),
    "slope_field": (("dy_dx_expr",), frozenset({"dy_dx_expr", "step_px", "curve_init"})),
    "dist_bar_balance": (("xs", "ps_exprs"), frozenset({"xs", "ps_exprs", "show_fulcrum", "discrete_bars"})),
    "heatmap_2d_slice": (("density_expr",), frozenset({"density_expr", "slice_axis", "slice_pos_param"})),
    "point3_free": (("x", "y", "z"), frozenset({"x", "y", "z", "draggable"})),
    "point3_expr": (("x", "y", "z"), frozenset({"x", "y", "z"})),
    "point3_on_edge": (("mesh", "t_param"), frozenset({"mesh", "edge", "edge_param", "edge_map", "t_param", "draggable"})),
    "polyhedron": (("preset",), frozenset({"preset", "size", "scale_xyz", "atoms", "bonds", "hlr_dashed", "back_dash", "label_vertices"})),
    "segment3": (("a", "b"), frozenset({"a", "b"})),
    "polygon3": (("pts",), frozenset({"pts"})),
    "sphere": (("center", "radius_expr"), frozenset({"center", "radius_expr", "wireframe_rings"})),
    "cylinder_cone": (("kind", "base_center", "radius_expr", "height_expr"), frozenset({"kind", "base_center", "radius_expr", "height_expr"})),
    "plane_3pt": (("a", "b", "c"), frozenset({"a", "b", "c"})),
    "section_poly": (("mesh", "plane"), frozenset({"mesh", "plane", "hlr_split"})),
    "unfold_net": (("mesh", "fold_param"), frozenset({"mesh", "fold_param", "show_geodesic"})),
    "surface_3d": (("z_expr", "x_range", "y_range"), frozenset({"z_expr", "x_range", "y_range", "grid", "project_contours"})),
    "vector3": (("origin", "tip"), frozenset({"origin", "tip"})),
    "helix3": (("r_expr", "pitch_expr", "turns_expr"), frozenset({"r_expr", "pitch_expr", "turns_expr"})),
    "measure_poly3": (("poly", "prop"), frozenset({"poly", "prop"})),
    "measure_dist3": (("a", "b"), frozenset({"a", "b"})),
    "measure_angle3_deg": (("a", "vertex", "c"), frozenset({"a", "vertex", "c"})),
}

_NODE_REF_SINGLE_KEYS: Final[tuple[str, ...]] = (
    "a", "b", "c", "d", "p", "o", "vertex", "center", "through", "circle",
    "c1", "c2", "from", "src", "point", "fn_id", "f_id", "g_id", "mesh", "plane",
    "poly", "base_center", "origin", "tip",
)
_NODE_EXPR_KEYS: Final[tuple[str, ...]] = (
    "ratio_expr", "radius_expr", "deg_expr", "dx_expr", "dy_expr", "scale_expr",
    "expr", "x_expr", "y_expr", "r_expr", "e_expr", "p_expr", "x0_expr", "h_expr",
    "a_expr", "b_expr", "dy_dx_expr", "density_expr", "z_expr", "pitch_expr",
    "turns_expr", "height_expr",
)


def _extract_node_deps(node: Mapping[str, Any], node_ids: set[str]) -> list[str]:
    deps: list[str] = []
    seen: set[str] = set()

    def _add(nid: str) -> None:
        if nid in node_ids and nid not in seen:
            seen.add(nid)
            deps.append(nid)

    for key in _NODE_REF_SINGLE_KEYS:
        if isinstance(node.get(key), str):
            _add(node[key])
    if isinstance(node.get("pts"), list):
        for ref in node["pts"]:
            if isinstance(ref, str):
                _add(ref)

    expr_strings: list[str] = []
    if node.get("op") in ("point_expr", "point3_expr"):
        expr_strings.extend(node[c] for c in ("x", "y", "z") if isinstance(node.get(c), str))
    if isinstance(node.get("ps_exprs"), list):
        expr_strings.extend(p for p in node["ps_exprs"] if isinstance(p, str))
    if isinstance(node.get("curve_init"), (list, tuple)):
        expr_strings.extend(p for p in node["curve_init"] if isinstance(p, str))

    for ex in expr_strings:
        for ident in extract_expr_identifiers(ex):
            m = _PT_COORD_RE.match(ident)
            _add(m.group(1) if m else ident)
    for k in _NODE_EXPR_KEYS:
        if isinstance(node.get(k), str):
            for ident in extract_expr_identifiers(node[k]):
                if k == "z_expr" and ident in ("x", "y"):
                    continue
                m = _PT_COORD_RE.match(ident)
                _add(m.group(1) if m else ident)
    return deps


def _kahn_toposort_check(nodes: list[Mapping[str, Any]], node_ids: set[str], errors: list[str]) -> None:
    adj: dict[str, list[str]] = {str(n["id"]): [] for n in nodes if isinstance(n.get("id"), str)}
    indeg: dict[str, int] = {nid: 0 for nid in adj}
    for n in nodes:
        nid = n.get("id")
        if not isinstance(nid, str) or nid not in adj:
            continue
        for dep in _extract_node_deps(n, node_ids):
            if dep == nid:
                errors.append(f"nodes: self-cycle detected on node {nid!r}")
                return
            adj[dep].append(nid)
            indeg[nid] += 1
    q: deque[str] = deque(nid for nid, deg in indeg.items() if deg == 0)
    visited = 0
    while q:
        cur = q.popleft()
        visited += 1
        for nxt in adj[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                q.append(nxt)
    if visited != len(adj):
        errors.append(f"nodes: dependency cycle detected involving {sorted(nid for nid, d in indeg.items() if d > 0)}")


def _validate_nodes(
    nodes: Any,
    engine: str,
    param_map: Mapping[str, Mapping[str, Any]],
    errors: list[str],
) -> set[str]:
    node_ids: set[str] = set()
    if not isinstance(nodes, list):
        errors.append("nodes: must be a list")
        return node_ids
    if not (1 <= len(nodes) <= 160):
        errors.append(f"nodes: length {len(nodes)} must be in [1, 160]")
        return node_ids

    allowed_ops = EUCLID2D_OPS if engine == "euclid2d" else ANALYTIC2D_OPS if engine == "analytic2d" else SPATIAL3D_OPS
    valid_nodes: list[Mapping[str, Any]] = []
    for idx, node in enumerate(nodes):
        path = f"nodes[{idx}]"
        if not isinstance(node, Mapping):
            errors.append(f"{path}: must be a mapping")
            continue
        nid = node.get("id")
        if not isinstance(nid, str) or not _NODE_ID_RE.fullmatch(nid):
            errors.append(f"{path}.id: invalid node id {nid!r}")
        elif nid in node_ids:
            errors.append(f"{path}.id: duplicate node id {nid!r}")
        else:
            node_ids.add(nid)
            valid_nodes.append(node)

        op = node.get("op")
        if not isinstance(op, str) or op not in allowed_ops:
            errors.append(f"{path}.op: {op!r} is not allowed for engine {engine!r}")
            continue
        req_keys, op_allowed = _NODE_OP_SPECS[op]
        _check_unknown_keys(node, _NODE_COMMON_KEYS | op_allowed, path, errors)
        for rk in req_keys:
            if node.get(rk) is None:
                errors.append(f"{path}.{rk}: required for op {op!r}")

        _check_safe_text(node.get("label"), f"{path}.label", errors, max_len=80)
        _check_safe_text(node.get("byrne_ref"), f"{path}.byrne_ref", errors, max_len=48)
        for bf in ("hidden", "dashed"):
            if bf in node and node[bf] is not None and not isinstance(node[bf], bool):
                errors.append(f"{path}.{bf}: must be bool")
        if "tone" in node and node["tone"] is not None and node["tone"] not in VALID_TONES:
            errors.append(f"{path}.tone: invalid {node['tone']!r}")
        if "stroke_w" in node and node["stroke_w"] is not None:
            if not _is_finite_num(node["stroke_w"]) or float(node["stroke_w"]) <= 0.0:
                errors.append(f"{path}.stroke_w: must be positive finite number")
        if "fill_alpha" in node and node["fill_alpha"] is not None:
            if not _is_finite_num(node["fill_alpha"]) or not (0.0 <= float(node["fill_alpha"]) <= 1.0):
                errors.append(f"{path}.fill_alpha: must be in [0, 1]")

        if op in ("point_free", "point3_free"):
            for c in (("x", "y") if op == "point_free" else ("x", "y", "z")):
                if not _is_finite_num(node.get(c)): errors.append(f"{path}.{c}: must be finite number")
        elif op in ("point_expr", "point3_expr"):
            for c in (("x", "y") if op == "point_expr" else ("x", "y", "z")):
                _check_expr(node.get(c), f"{path}.{c}", errors)
        elif op == "point_on_circle":
            if not node.get("angle_param") and not node.get("angle_deg_param"):
                errors.append(f"{path}: point_on_circle requires 'angle_param' or 'angle_deg_param'")
            for pk in ("angle_param", "angle_deg_param"):
                if pk in node and node[pk] is not None and node[pk] not in param_map:
                    errors.append(f"{path}.{pk}: unknown param {node[pk]!r}")
        elif op in ("point_on_line", "point_on_segment"):
            if isinstance(node.get("t_param"), str) and node["t_param"] not in param_map:
                errors.append(f"{path}.t_param: unknown param {node['t_param']!r}")
        elif op == "circle":
            if node.get("radius_expr") is None and node.get("through") is None:
                errors.append(f"{path}: circle requires 'radius_expr' or 'through'")
        elif op == "transform_pt":
            if node.get("kind") not in ("translate", "rotate", "reflect_line", "reflect_point", "homothety"):
                errors.append(f"{path}.kind: invalid transform_pt kind {node.get('kind')!r}")
            if "deg" in node and node["deg"] is not None and not _is_finite_num(node["deg"]):
                errors.append(f"{path}.deg: must be finite number")
        elif op in ("polygon", "polygon3"):
            if not isinstance(node.get("pts"), list) or len(node["pts"]) < 3:
                errors.append(f"{path}.pts: {op} requires >= 3 vertex ids")
        elif op == "locus":
            if isinstance(node.get("driver_param"), str) and node["driver_param"] not in param_map:
                errors.append(f"{path}.driver_param: unknown param {node['driver_param']!r}")
        elif op == "riemann_sum":
            if node.get("rule") not in ("left", "mid", "right", "trap"):
                errors.append(f"{path}.rule: invalid {node.get('rule')!r}")
            if isinstance(node.get("n_param"), str) and node["n_param"] not in param_map:
                errors.append(f"{path}.n_param: unknown param {node['n_param']!r}")
        elif op == "taylor_poly":
            if isinstance(node.get("order_param"), str) and node["order_param"] not in param_map:
                errors.append(f"{path}.order_param: unknown param {node['order_param']!r}")
        elif op == "dist_bar_balance":
            xs, ps = node.get("xs"), node.get("ps_exprs")
            if not isinstance(xs, list) or not xs or not all(_is_finite_num(v) for v in xs):
                errors.append(f"{path}.xs: must be non-empty list of finite numbers")
            if not isinstance(ps, list) or not ps:
                errors.append(f"{path}.ps_exprs: must be non-empty list of expressions")
            elif isinstance(xs, list) and len(xs) != len(ps):
                errors.append(f"{path}: len(xs) != len(ps_exprs)")
            if isinstance(ps, list):
                for pi, pex in enumerate(ps):
                    _check_expr(pex, f"{path}.ps_exprs[{pi}]", errors)
        elif op == "slope_field" and isinstance(node.get("curve_init"), (list, tuple)):
            ci = node["curve_init"]
            if len(ci) != 2:
                errors.append(f"{path}.curve_init: must have 2 expressions")
            else:
                _check_expr(ci[0], f"{path}.curve_init[0]", errors)
                _check_expr(ci[1], f"{path}.curve_init[1]", errors)
        elif op == "point3_on_edge":
            if not node.get("edge") and not node.get("edge_param"): errors.append(f"{path}: point3_on_edge requires 'edge' or 'edge_param'")
            for pk in ("t_param", "edge_param"):
                if node.get(pk) is not None and node[pk] not in param_map: errors.append(f"{path}.{pk}: unknown param {node[pk]!r}")
            em = node.get("edge_map")
            if em is not None and (not isinstance(em, Mapping) or any(not isinstance(k, str) or not (isinstance(v, str) or (isinstance(v, list) and all(isinstance(s, str) for s in v))) for k, v in em.items())):
                errors.append(f"{path}.edge_map: must map str to str or list[str]")
        elif op == "polyhedron":
            if node.get("preset") not in VALID_POLYHEDRON_PRESETS: errors.append(f"{path}.preset: invalid {node.get('preset')!r}")
            if node.get("size") is not None and (not _is_finite_num(node["size"]) or float(node["size"]) <= 0.0): errors.append(f"{path}.size: must be positive finite number")
            sc = node.get("scale_xyz")
            if sc is not None and (not isinstance(sc, (list, tuple)) or len(sc) != 3 or not all(_is_finite_num(v) and float(v) > 0.0 for v in sc)):
                errors.append(f"{path}.scale_xyz: must be 3 positive finite numbers")
            atoms = node.get("atoms")
            if node.get("preset") == "custom" and (not isinstance(atoms, list) or not atoms): errors.append(f"{path}.atoms: custom preset requires non-empty atoms list")
            if atoms is not None and not isinstance(atoms, list): errors.append(f"{path}.atoms: must be list")
            elif isinstance(atoms, list):
                for ai, at in enumerate(atoms):
                    if not isinstance(at, Mapping): errors.append(f"{path}.atoms[{ai}]: must be mapping"); continue
                    _check_unknown_keys(at, frozenset({"pos", "r", "tone", "label"}), f"{path}.atoms[{ai}]", errors)
                    pos = at.get("pos")
                    if not isinstance(pos, (list, tuple)) or len(pos) != 3 or not all(_is_finite_num(c) for c in pos): errors.append(f"{path}.atoms[{ai}].pos: must be 3 finite numbers")
                    if not _is_finite_num(at.get("r")) or float(at["r"]) <= 0.0: errors.append(f"{path}.atoms[{ai}].r: must be positive finite number")
                    if at.get("tone") is not None and at["tone"] not in VALID_TONES: errors.append(f"{path}.atoms[{ai}].tone: invalid {at['tone']!r}")
                    _check_safe_text(at.get("label"), f"{path}.atoms[{ai}].label", errors, max_len=32)
            bnds = node.get("bonds")
            if bnds is not None and not isinstance(bnds, list): errors.append(f"{path}.bonds: must be list")
            elif isinstance(bnds, list):
                na = len(atoms) if isinstance(atoms, list) else None
                for bi, b in enumerate(bnds):
                    if not isinstance(b, (list, tuple)) or len(b) != 2 or not (all(_is_strict_int(x) and (na is None or 0 <= int(x) < na) for x in b) or all(isinstance(x, str) and x for x in b)):
                        errors.append(f"{path}.bonds[{bi}]: must be [i, j] atom indices or vertex labels")
        elif op == "cylinder_cone" and node.get("kind") not in ("cylinder", "cone", "frustum"):
            errors.append(f"{path}.kind: invalid cylinder_cone kind {node.get('kind')!r}")
        elif op == "unfold_net":
            fp = node.get("fold_param")
            if not isinstance(fp, str) or fp not in param_map: errors.append(f"{path}.fold_param: invalid or unknown param {fp!r}")
            sg = node.get("show_geodesic")
            if sg is not None and not isinstance(sg, bool):
                if not isinstance(sg, Mapping): errors.append(f"{path}.show_geodesic: must be bool or {{start, end}} mapping")
                else:
                    _check_unknown_keys(sg, frozenset({"start", "end"}), f"{path}.show_geodesic", errors)
                    for ek in ("start", "end"):
                        ev = sg.get(ek)
                        if not (isinstance(ev, str) and ev) and not (isinstance(ev, (list, tuple)) and len(ev) == 2 and all(_is_finite_num(x) for x in ev)):
                            errors.append(f"{path}.show_geodesic.{ek}: must be str or [u, v]")
        elif op == "surface_3d":
            for rk in ("x_range", "y_range"):
                rg = node.get(rk)
                if not isinstance(rg, (list, tuple)) or len(rg) != 2 or not all(_is_finite_num(v) for v in rg) or float(rg[0]) >= float(rg[1]):
                    errors.append(f"{path}.{rk}: must be [lo, hi] with lo < hi")
            if node.get("grid") is not None and (not _is_strict_int(node["grid"]) or not (6 <= int(node["grid"]) <= 48)): errors.append(f"{path}.grid: must be int in [6, 48]")
            if node.get("project_contours") is not None and not isinstance(node["project_contours"], bool): errors.append(f"{path}.project_contours: must be bool")
        elif op == "measure_poly3" and node.get("prop") not in ("area", "perimeter", "perim", "nv", "n_vertices", "dihedral_deg", "volume"):
            errors.append(f"{path}.prop: invalid {node.get('prop')!r}")

        for ek in _NODE_EXPR_KEYS:
            if ek in node and node[ek] is not None:
                _check_expr(node[ek], f"{path}.{ek}", errors)

    for idx, node in enumerate(valid_nodes):
        path = f"nodes[{idx}]"
        for rk in _NODE_REF_SINGLE_KEYS:
            if rk in node and node[rk] is not None:
                ref = node[rk]
                if not isinstance(ref, str) or ref not in node_ids:
                    errors.append(f"{path}.{rk}: unknown node reference {ref!r}")
        if isinstance(node.get("pts"), list):
            for pi, ref in enumerate(node["pts"]):
                if not isinstance(ref, str) or ref not in node_ids:
                    errors.append(f"{path}.pts[{pi}]: unknown node reference {ref!r}")

    if valid_nodes:
        _kahn_toposort_check(valid_nodes, node_ids, errors)
    return node_ids


def _validate_param_values_map(values: Any, param_map: Mapping[str, Mapping[str, Any]], path: str, errors: list[str]) -> None:
    if not isinstance(values, Mapping):
        errors.append(f"{path}: must be a mapping")
        return
    for pk, pv in values.items():
        if pk not in param_map:
            errors.append(f"{path}.{pk}: unknown param {pk!r}")
            continue
        p = param_map[pk]
        opts = {o["value"] for o in p.get("options", []) if isinstance(o, Mapping) and isinstance(o.get("value"), str)}
        _check_param_value(pv, str(p.get("kind")), opts, p.get("min"), p.get("max"), f"{path}.{pk}", errors)


def validate_geom_scene(scene: Mapping[str, Any]) -> list[str]:
    """Strictly validate a ``lucern.geom.v1`` scene dict. Returns ``[]`` if valid."""
    if not isinstance(scene, Mapping):
        return [f"scene: expected mapping, got {type(scene).__name__}"]

    errors: list[str] = []
    _check_unknown_keys(scene, _TOP_LEVEL_KEYS, "scene", errors)
    if scene.get("schema_version") != "lucern.geom.v1":
        errors.append(f"schema_version: expected 'lucern.geom.v1', got {scene.get('schema_version')!r}")
    sid = scene.get("scene_id")
    if not isinstance(sid, str) or not _SCENE_ID_RE.fullmatch(sid):
        errors.append(f"scene_id: invalid {sid!r}")
    engine = scene.get("engine")
    if not isinstance(engine, str) or engine not in VALID_ENGINES:
        errors.append(f"engine: invalid {engine!r}")
        engine = "euclid2d"
    if scene.get("register") is not None and scene.get("register") not in VALID_REGISTERS:
        errors.append(f"register: invalid {scene.get('register')!r}")
    if scene.get("lang") is not None and scene.get("lang") not in VALID_LANGS:
        errors.append(f"lang: invalid {scene.get('lang')!r}")

    _check_safe_text(scene.get("title_zh"), "title_zh", errors, required=True, max_len=120)
    _check_safe_text(scene.get("title_en"), "title_en", errors, max_len=120)
    _check_safe_text(scene.get("subtitle_zh"), "subtitle_zh", errors, max_len=240)
    _check_safe_text(scene.get("subtitle_en"), "subtitle_en", errors, max_len=240)

    if scene.get("byrne_palette") is not None:
        bp = scene["byrne_palette"]
        if not isinstance(bp, Mapping):
            errors.append("byrne_palette: must be a mapping")
        else:
            for bk, bv in bp.items():
                if not isinstance(bk, str) or bv not in VALID_TONES:
                    errors.append(f"byrne_palette[{bk!r}]: invalid tone {bv!r}")

    _validate_viewport(scene.get("viewport"), engine, errors)
    param_map = _validate_params(scene.get("params"), errors)
    node_ids = _validate_nodes(scene.get("nodes"), engine, param_map, errors)

    if scene.get("display") is not None:
        disp = scene["display"]
        if not isinstance(disp, Mapping):
            errors.append("display: must be a mapping")
        else:
            _check_unknown_keys(disp, _DISPLAY_KEYS, "display", errors)
            if disp.get("label_mode") not in VALID_LABEL_MODES:
                errors.append(f"display.label_mode: invalid {disp.get('label_mode')!r}")
            for bf in ("hide_axes_ticks", "is_intuition_diagram"):
                if disp.get(bf) is not None and not isinstance(disp[bf], bool):
                    errors.append(f"display.{bf}: must be bool")
            _check_safe_text(disp.get("proof_bridge_zh"), "display.proof_bridge_zh", errors, max_len=300)
            _check_safe_text(disp.get("proof_bridge_en"), "display.proof_bridge_en", errors, max_len=300)

    if scene.get("marks") is not None:
        if not isinstance(scene["marks"], list):
            errors.append("marks: must be a list")
        else:
            mspecs: dict[str, tuple[tuple[str, ...], frozenset[str]]] = {
                "right_angle": (("id", "kind", "a", "vertex", "c"), frozenset({"id", "kind", "a", "vertex", "c", "size_px", "tone"})),
                "angle_arc": (("id", "kind", "a", "vertex", "c"), frozenset({"id", "kind", "a", "vertex", "c", "arcs", "tone"})),
                "tick": (("id", "kind", "a", "b"), frozenset({"id", "kind", "a", "b", "count", "tone"})),
                "parallel_arrow": (("id", "kind", "a", "b"), frozenset({"id", "kind", "a", "b", "count", "tone"})),
                "measure_seg": (("id", "kind", "a", "b", "value_expr"), frozenset({"id", "kind", "a", "b", "prefix", "value_expr", "precision", "unit", "tone"})),
            }
            for i, m in enumerate(scene["marks"]):
                mp = f"marks[{i}]"
                if not isinstance(m, Mapping) or m.get("kind") not in mspecs:
                    errors.append(f"{mp}: invalid mark or kind")
                    continue
                rk, ak = mspecs[m["kind"]]
                _check_unknown_keys(m, ak, mp, errors)
                for req in rk:
                    if m.get(req) is None:
                        errors.append(f"{mp}.{req}: required")
                for pk in ("a", "b", "c", "vertex"):
                    if m.get(pk) is not None and m[pk] not in node_ids:
                        errors.append(f"{mp}.{pk}: unknown node {m[pk]!r}")
                if m.get("tone") is not None and m["tone"] not in VALID_TONES:
                    errors.append(f"{mp}.tone: invalid {m['tone']!r}")
                _check_safe_text(m.get("prefix"), f"{mp}.prefix", errors, max_len=40)
                _check_safe_text(m.get("unit"), f"{mp}.unit", errors, max_len=24)
                if m["kind"] == "measure_seg":
                    _check_expr(m.get("value_expr"), f"{mp}.value_expr", errors)

    if scene.get("auxiliary_steps") is not None:
        if not isinstance(scene["auxiliary_steps"], list):
            errors.append("auxiliary_steps: must be a list")
        else:
            allow = frozenset({"step_index", "node_ids", "mark_ids", "reason_zh", "reason_en"})
            for i, st in enumerate(scene["auxiliary_steps"]):
                sp = f"auxiliary_steps[{i}]"
                if not isinstance(st, Mapping):
                    errors.append(f"{sp}: must be a mapping")
                    continue
                _check_unknown_keys(st, allow, sp, errors)
                if not _is_strict_int(st.get("step_index")) or int(st["step_index"]) < 0:
                    errors.append(f"{sp}.step_index: must be non-negative int")
                if not isinstance(st.get("node_ids"), list) or any(nid not in node_ids for nid in st["node_ids"]):
                    errors.append(f"{sp}.node_ids: invalid or unknown node id")
                _check_safe_text(st.get("reason_zh"), f"{sp}.reason_zh", errors, required=True, max_len=360)
                _check_safe_text(st.get("reason_en"), f"{sp}.reason_en", errors, max_len=360)

    if scene.get("readouts") is not None:
        if not isinstance(scene["readouts"], list):
            errors.append("readouts: must be a list")
        else:
            for i, ro in enumerate(scene["readouts"]):
                rp = f"readouts[{i}]"
                if not isinstance(ro, Mapping):
                    errors.append(f"{rp}: must be a mapping")
                    continue
                _check_unknown_keys(ro, _READOUT_KEYS, rp, errors)
                _check_safe_text(ro.get("id"), f"{rp}.id", errors, required=True, max_len=48)
                _check_safe_text(ro.get("label_zh"), f"{rp}.label_zh", errors, required=True, max_len=80)
                _check_safe_text(ro.get("label_en"), f"{rp}.label_en", errors, max_len=80)
                _check_safe_text(ro.get("unit"), f"{rp}.unit", errors, max_len=24)
                _check_safe_text(ro.get("fallback_zh"), f"{rp}.fallback_zh", errors, max_len=160)
                _check_safe_text(ro.get("byrne_ref"), f"{rp}.byrne_ref", errors, max_len=48)
                _check_expr(ro.get("expr"), f"{rp}.expr", errors)
                if ro.get("tone") is not None and ro["tone"] not in VALID_TONES:
                    errors.append(f"{rp}.tone: invalid {ro['tone']!r}")
                if ro.get("mask_unknown") is not None and not isinstance(ro["mask_unknown"], bool):
                    errors.append(f"{rp}.mask_unknown: must be bool")
                if ro.get("precision") is not None and (not _is_strict_int(ro["precision"]) or not (0 <= int(ro["precision"]) <= 8)):
                    errors.append(f"{rp}.precision: must be int in [0, 8]")
                sk = ro.get("skip_if_undefined")
                if sk is not None and (not isinstance(sk, list) or not all(isinstance(n, str) and n in node_ids for n in sk)):
                    errors.append(f"{rp}.skip_if_undefined: must list valid node ids")

    for group, allow, req_vals, req_cex in (
        ("presets", frozenset({"id", "label_zh", "label_en", "values", "misconception_code", "note_zh"}), True, False),
        ("branches", frozenset({"id", "label_zh", "label_en", "condition_zh", "values", "note_zh"}), True, False),
        ("witness_family", frozenset({"id", "label_zh", "label_en", "values", "node_overrides", "note_zh"}), False, False),
        ("break_premise", frozenset({"id", "label_zh", "label_en", "values", "node_overrides", "counterexample_zh"}), False, True),
    ):
        items = scene.get(group)
        if items is None:
            continue
        if not isinstance(items, list):
            errors.append(f"{group}: must be a list")
            continue
        for i, it in enumerate(items):
            gp = f"{group}[{i}]"
            if not isinstance(it, Mapping):
                errors.append(f"{gp}: must be a mapping")
                continue
            _check_unknown_keys(it, allow, gp, errors)
            _check_safe_text(it.get("id"), f"{gp}.id", errors, required=True, max_len=48)
            _check_safe_text(it.get("label_zh"), f"{gp}.label_zh", errors, required=True, max_len=80)
            _check_safe_text(it.get("label_en"), f"{gp}.label_en", errors, max_len=80)
            _check_safe_text(it.get("note_zh"), f"{gp}.note_zh", errors, max_len=200)
            _check_safe_text(it.get("condition_zh"), f"{gp}.condition_zh", errors, max_len=160)
            if req_cex:
                _check_safe_text(it.get("counterexample_zh"), f"{gp}.counterexample_zh", errors, required=True, max_len=240)
            if req_vals or it.get("values") is not None:
                _validate_param_values_map(it.get("values"), param_map, f"{gp}.values", errors)

    if scene.get("step_keyframes") is not None:
        if not isinstance(scene["step_keyframes"], list):
            errors.append("step_keyframes: must be a list")
        else:
            allow = frozenset({"frame_index", "values", "reveal_aux_up_to", "highlight_refs", "camera", "duration_ms"})
            for i, kf in enumerate(scene["step_keyframes"]):
                kp = f"step_keyframes[{i}]"
                if not isinstance(kf, Mapping):
                    errors.append(f"{kp}: must be a mapping")
                    continue
                _check_unknown_keys(kf, allow, kp, errors)
                if not _is_strict_int(kf.get("frame_index")) or int(kf["frame_index"]) < 0:
                    errors.append(f"{kp}.frame_index: must be non-negative int")
                if kf.get("values") is not None:
                    _validate_param_values_map(kf["values"], param_map, f"{kp}.values", errors)

    if scene.get("sandbox_tools") is not None:
        st = scene["sandbox_tools"]
        if not isinstance(st, list) or not all(t in VALID_SANDBOX_TOOLS for t in st):
            errors.append("sandbox_tools: must be list of valid sandbox tool names")

    if scene.get("challenge") is not None:
        ch = scene["challenge"]
        if not isinstance(ch, Mapping):
            errors.append("challenge: must be a mapping")
        else:
            allow = frozenset({"prompt_zh", "prompt_en", "lhs_expr", "op", "rhs_expr", "tol", "hint_zh", "success_zh", "mutates_mastery"})
            _check_unknown_keys(ch, allow, "challenge", errors)
            _check_safe_text(ch.get("prompt_zh"), "challenge.prompt_zh", errors, required=True, max_len=240)
            _check_safe_text(ch.get("prompt_en"), "challenge.prompt_en", errors, max_len=240)
            _check_safe_text(ch.get("hint_zh"), "challenge.hint_zh", errors, required=True, max_len=240)
            _check_safe_text(ch.get("success_zh"), "challenge.success_zh", errors, required=True, max_len=240)
            _check_expr(ch.get("lhs_expr"), "challenge.lhs_expr", errors)
            _check_expr(ch.get("rhs_expr"), "challenge.rhs_expr", errors)
            if ch.get("op") not in VALID_COMPARE_OPS:
                errors.append(f"challenge.op: invalid {ch.get('op')!r}")
            if ch.get("tol") is not None and (not _is_finite_num(ch["tol"]) or float(ch["tol"]) <= 0.0):
                errors.append("challenge.tol: must be positive finite number")
            mm = ch.get("mutates_mastery", None)
            if type(mm) is not bool or mm is not False:
                errors.append("challenge.mutates_mastery: MUST be literal False")

    if scene.get("invariants") is not None:
        if not isinstance(scene["invariants"], list):
            errors.append("invariants: must be a list")
        else:
            allow = frozenset({"name", "expr", "tol", "when", "skip_if_undefined"})
            for i, inv in enumerate(scene["invariants"]):
                ip = f"invariants[{i}]"
                if not isinstance(inv, Mapping):
                    errors.append(f"{ip}: must be a mapping")
                    continue
                _check_unknown_keys(inv, allow, ip, errors)
                _check_safe_text(inv.get("name"), f"{ip}.name", errors, required=True, max_len=64)
                _check_expr(inv.get("expr"), f"{ip}.expr", errors)
                if inv.get("tol") is not None and (not _is_finite_num(inv["tol"]) or float(inv["tol"]) <= 0.0):
                    errors.append(f"{ip}.tol: must be positive finite number")
                sk = inv.get("skip_if_undefined")
                if sk is not None and (not isinstance(sk, list) or not all(isinstance(n, str) and n in node_ids for n in sk)):
                    errors.append(f"{ip}.skip_if_undefined: must list valid node ids")
                if inv.get("when") is not None:
                    if not isinstance(inv["when"], list):
                        errors.append(f"{ip}.when: must be a list")
                    else:
                        for wi, cond in enumerate(inv["when"]):
                            wp = f"{ip}.when[{wi}]"
                            if not isinstance(cond, Mapping):
                                errors.append(f"{wp}: must be a mapping")
                                continue
                            _check_unknown_keys(cond, frozenset({"param", "op", "value", "tol"}), wp, errors)
                            if cond.get("param") not in param_map:
                                errors.append(f"{wp}.param: unknown param {cond.get('param')!r}")
                            if cond.get("op") not in VALID_COMPARE_OPS:
                                errors.append(f"{wp}.op: invalid {cond.get('op')!r}")
                            if "value" not in cond:
                                errors.append(f"{wp}.value: required")

    return errors


def assert_valid_geom_scene(scene: Mapping[str, Any]) -> None:
    """Raise ``ValueError`` if ``validate_geom_scene(scene)`` returns any errors."""
    errs = validate_geom_scene(scene)
    if errs:
        raise ValueError("Invalid lucern.geom.v1 scene: " + "; ".join(errs[:8]))


__all__ = [
    "ANALYTIC2D_CORE_OPS", "ANALYTIC2D_HELPER_OPS", "ANALYTIC2D_OPS", "ChallengeDict",
    "CompareOp", "DisplayDict", "EUCLID2D_OPS", "GeomEngineKind", "GeomNodeDict",
    "LabelMode", "LucernGeomSceneV1Dict", "ParamRole", "ParamSpecDict", "SPATIAL3D_OPS",
    "SemanticTone", "VALID_COMPARE_OPS", "VALID_ENGINES", "VALID_LABEL_MODES", "VALID_LANGS",
    "VALID_PARAM_KINDS", "VALID_PARAM_ROLES", "VALID_POLYHEDRON_PRESETS", "VALID_PROJECTIONS", "VALID_REGISTERS",
    "VALID_SANDBOX_TOOLS", "VALID_TONES", "assert_valid_geom_scene", "validate_geom_scene",
]
