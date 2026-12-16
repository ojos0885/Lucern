"""Built-in and bundled visualizer type declarations."""

from __future__ import annotations

import ast
import json
import math
import re
from typing import Any

from deeptutor.tools.vision.ggb_validator import validate_ggbscript

from .protocol import VisualizerManifest, VisualizerPlugin

_GENERAL = """
Generate the visualization itself, not an essay about it. Keep labels concise,
use a coherent visual hierarchy, and include only elements that help the stated
learning goal. The payload must be complete and directly renderable. Do not put
Markdown fences around the payload passed to submit_visualization.
""".strip()


_KIT_OPT_IN_RE = re.compile(
    r"<(?:html|body)\b[^>]*\bdata-(?:register|lucern-kit)(?:\s*=|[\s/>])",
    re.IGNORECASE,
)
_KIT_INTERACTIVE_RE = re.compile(
    r'\bclass\s*=\s*["\'][^"\']*\bve-steps\b|\bdata-(?:s|ref)\s*=',
    re.IGNORECASE,
)


def _text_validator(render_type: str):
    def _check_structure(raw: str) -> tuple[bool, Any, str]:
        from deeptutor.agents.visualize.utils import validate_visualization

        ok, error = validate_visualization(raw, render_type)
        if not ok:
            return False, None, error
        if render_type == "svg":
            lowered = raw.lower()
            if "<title" not in lowered or "<desc" not in lowered:
                return (
                    False,
                    None,
                    "SVG must include direct <title> and <desc> accessibility elements",
                )
        if render_type == "html":
            lowered = raw.lower()
            kit_declarative_exempt = bool(
                _KIT_OPT_IN_RE.search(raw) and _KIT_INTERACTIVE_RE.search(raw)
            )
            if kit_declarative_exempt:
                required = ("<!doctype", "<html", "<body")
                missing = [token for token in required if token not in lowered]
                if missing:
                    return (
                        False,
                        None,
                        "Interactive HTML must be a complete document with doctype, html "
                        f"and body; missing: {', '.join(missing)}",
                    )
                return True, raw, ""

            required = ("<!doctype", "<html", "<body", "<script")
            missing = [token for token in required if token not in lowered]
            if missing:
                return (
                    False,
                    None,
                    "Interactive HTML must be a complete document with doctype, html, "
                    f"body and script; missing: {', '.join(missing)}",
                )
            if 'name="viewport"' not in lowered and "name='viewport'" not in lowered:
                return False, None, "Interactive HTML must include a viewport meta tag"
            has_control = any(token in lowered for token in ("<button", "<input", "<select"))
            if not has_control:
                return False, None, "Interactive HTML must include a learner control"
            if not any(k in lowered for k in ("reset", "重置", "复位", "还原")):
                return False, None, "Interactive HTML must include a reset control"
            if "aria-label" not in lowered and "<label" not in lowered:
                return False, None, "Interactive controls need labels or aria-labels"
        return True, raw, ""

    def validate(raw: str) -> tuple[bool, Any, str]:
        if render_type in {"html", "svg"}:
            from deeptutor.agents.visualize.utils import audit_visualization_payload

            audit = audit_visualization_payload(raw, render_type, attempt=1)
            if not audit.ok:
                return False, None, audit.error
            return _check_structure(audit.normalized_payload)
        return _check_structure(raw)

    validate._check_structure = _check_structure  # type: ignore[attr-defined]
    return validate


def _json_visualization_validator(render_type: str):
    def validate(raw: str) -> tuple[bool, Any, str]:
        from deeptutor.agents.visualize.utils import validate_visualization

        ok, error = validate_visualization(raw, render_type)
        if not ok:
            return False, None, error
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:  # defensive; validator is strict JSON
            return False, None, str(exc)
        if render_type == "chartjs":
            supported = {
                "bar",
                "bubble",
                "doughnut",
                "line",
                "pie",
                "polarArea",
                "radar",
                "scatter",
            }
            chart_type = data.get("type") if isinstance(data, dict) else None
            if chart_type not in supported:
                return False, None, f"unsupported Chart.js type: {chart_type}"
            chart_data = data.get("data")
            if not isinstance(chart_data, dict):
                return False, None, "Chart.js data must be an object"
            datasets = chart_data.get("datasets")
            if not isinstance(datasets, list) or not datasets:
                return False, None, "Chart.js data.datasets must be a non-empty array"
            for index, dataset in enumerate(datasets):
                if not isinstance(dataset, dict):
                    return False, None, f"Chart.js dataset {index} must be an object"
                if not str(dataset.get("label") or "").strip():
                    return False, None, f"Chart.js dataset {index} needs a label"
                if not isinstance(dataset.get("data"), list) or not dataset["data"]:
                    return False, None, f"Chart.js dataset {index} needs non-empty data"
            if "options" in data and not isinstance(data["options"], dict):
                return False, None, "Chart.js options must be an object"
        return True, data, ""

    return validate


def _geogebra_validator(raw: str) -> tuple[bool, Any, str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"GeoGebra payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "GeoGebra payload must be a JSON object"
    commands = data.get("commands")
    if not isinstance(commands, list):
        return False, None, "GeoGebra payload.commands must be an array"
    clean_commands = [str(item).strip() for item in commands if str(item).strip()]
    if len(clean_commands) < 2:
        return False, None, "GeoGebra construction needs at least two commands"
    if len(clean_commands) > 100:
        return False, None, "GeoGebra construction exceeds the 100-command limit"
    fixed, warnings, errors = validate_ggbscript("\n".join(clean_commands))
    fixed_commands = [line.strip() for line in fixed.splitlines() if line.strip()]
    if errors or len(fixed_commands) < 2:
        return False, None, "; ".join(errors) or "no usable GeoGebra commands"
    app_name = str(data.get("app_name") or "geometry").strip().lower()
    if app_name not in {"geometry", "graphing", "3d", "classic"}:
        return False, None, f"unsupported GeoGebra app_name: {app_name}"
    view = data.get("view") if isinstance(data.get("view"), dict) else {}
    if not view:
        return False, None, "GeoGebra payload.view with coordinate bounds is required"
    normalized_view: dict[str, float] = {}
    for key in ("x_min", "x_max", "y_min", "y_max"):
        value = view.get(key)
        if value is None:
            continue
        try:
            normalized_view[key] = float(value)
        except (TypeError, ValueError):
            return False, None, f"GeoGebra view.{key} must be numeric"
    required_bounds = {"x_min", "x_max", "y_min", "y_max"}
    if set(normalized_view) != required_bounds:
        return False, None, "GeoGebra view must contain all four coordinate bounds"
    if normalized_view["x_min"] >= normalized_view["x_max"]:
        return False, None, "GeoGebra x_min must be smaller than x_max"
    if normalized_view["y_min"] >= normalized_view["y_max"]:
        return False, None, "GeoGebra y_min must be smaller than y_max"
    result: dict[str, Any] = {
        "app_name": app_name,
        "commands": fixed_commands,
    }
    result["view"] = normalized_view
    if warnings:
        result["validation_warnings"] = warnings
    return True, result, ""


_SAFE_MATH_FUNCS: dict[str, Any] = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "sinh": math.sinh,
    "cosh": math.cosh,
    "tanh": math.tanh,
    "exp": math.exp,
    "log": math.log10,
    "ln": math.log,
    "sqrt": math.sqrt,
    "abs": abs,
    "floor": math.floor,
    "ceil": math.ceil,
}
_SAFE_MATH_COLORS = {"cobalt", "teal", "amber", "rose", "purple", "emerald"}
_PARAM_IDENT_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_]{0,15}$")


def _normalize_math_expr(expr: str) -> str:
    s = expr.strip().replace("^", "**")
    # Expand common implicit multiplication patterns like 2x -> 2*x
    s = re.sub(r"(\d)\s*([a-zA-Z(])", r"\1*\2", s)
    s = re.sub(r"(\))\s*([a-zA-Z0-9(])", r"\1*\2", s)
    return s


def _eval_safe_ast(node: ast.AST, env: dict[str, float]) -> float:
    if isinstance(node, ast.Expression):
        return _eval_safe_ast(node.body, env)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id in env:
            return float(env[node.id])
        raise ValueError(f"unknown identifier '{node.id}'")
    if isinstance(node, ast.UnaryOp):
        val = _eval_safe_ast(node.operand, env)
        if isinstance(node.op, ast.UAdd):
            return val
        if isinstance(node.op, ast.USub):
            return -val
        raise ValueError("unsupported unary operator")
    if isinstance(node, ast.BinOp):
        left = _eval_safe_ast(node.left, env)
        right = _eval_safe_ast(node.right, env)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            if right == 0.0 or not math.isfinite(right):
                return float("nan")
            quotient = left / right
            return quotient if math.isfinite(quotient) else float("nan")
        if isinstance(node.op, ast.Pow):
            if abs(right) > 64:
                return float("nan")
            return float(left ** right)
        raise ValueError("unsupported binary operator")
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _SAFE_MATH_FUNCS:
            fname = getattr(node.func, "id", "<expr>")
            raise ValueError(f"unsupported function '{fname}'")
        if len(node.args) != 1 or node.keywords:
            raise ValueError(f"function '{node.func.id}' expects exactly 1 positional argument")
        arg = _eval_safe_ast(node.args[0], env)
        return float(_SAFE_MATH_FUNCS[node.func.id](arg))
    raise ValueError(f"disallowed syntax node '{type(node).__name__}'")


def _validate_math_expr(raw_expr: str, allowed_vars: set[str]) -> tuple[bool, str, str]:
    clean = str(raw_expr or "").strip()
    if not clean or len(clean) > 200:
        return False, "", "expression must be 1..200 characters"
    py_expr = _normalize_math_expr(clean)
    try:
        tree = ast.parse(py_expr, mode="eval")
    except SyntaxError as exc:
        return False, "", f"invalid math expression '{clean}': {exc.msg}"

    for sub in ast.walk(tree):
        if isinstance(sub, ast.Name):
            if sub.id not in allowed_vars and sub.id not in _SAFE_MATH_FUNCS:
                return False, "", f"undeclared symbol '{sub.id}' in '{clean}'"
        elif isinstance(
            sub,
            (
                ast.Attribute,
                ast.Subscript,
                ast.Lambda,
                ast.ListComp,
                ast.DictComp,
                ast.Import,
                ast.ImportFrom,
            ),
        ):
            return False, "", f"disallowed syntax in '{clean}'"
    return True, clean, ""


def _reactive_notebook_validator(raw: str) -> tuple[bool, Any, str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"Reactive STEM Lab payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "Reactive STEM Lab payload must be a JSON object"

    raw_controls = data.get("controls") or []
    raw_cells = data.get("cells") or []
    if not isinstance(raw_controls, list) or len(raw_controls) > 6:
        return False, None, "controls must be an array of at most 6 sliders"
    if not isinstance(raw_cells, list) or not (1 <= len(raw_cells) <= 8):
        return False, None, "cells must contain between 1 and 8 reactive cells"

    norm_controls: list[dict[str, Any]] = []
    allowed_vars: set[str] = {"pi", "e"}
    for idx, ctrl in enumerate(raw_controls):
        if not isinstance(ctrl, dict):
            return False, None, f"controls[{idx}] must be an object"
        name = str(ctrl.get("name") or "").strip()
        if not _PARAM_IDENT_RE.match(name) or name in {"x", "pi", "e"} or name in _SAFE_MATH_FUNCS:
            return False, None, f"controls[{idx}].name '{name}' is invalid or reserved"
        if name in allowed_vars:
            return False, None, f"duplicate control '{name}'"
        try:
            c_min = float(ctrl["min"])
            c_max = float(ctrl["max"])
            c_step = float(ctrl.get("step", (c_max - c_min) / 50.0 or 0.1))
            c_init = float(ctrl.get("initial", (c_min + c_max) / 2.0))
        except (KeyError, TypeError, ValueError):
            return False, None, f"controls[{idx}] requires numeric min, max, initial"
        if c_min >= c_max or c_step <= 0:
            return False, None, f"controls[{idx}] must satisfy min < max and step > 0"
        allowed_vars.add(name)
        norm_controls.append(
            {
                "name": name,
                "label": str(ctrl.get("label") or name)[:48],
                "min": c_min,
                "max": c_max,
                "step": c_step,
                "initial": min(c_max, max(c_min, c_init)),
                "unit": str(ctrl.get("unit") or "")[:16],
            }
        )

    # First collect all valid outputVar names so cells may declare in any order, then check acyclic DAG
    cell_outputs: set[str] = set()
    for idx, cell in enumerate(raw_cells):
        if not isinstance(cell, dict):
            return False, None, f"cells[{idx}] must be an object"
        out_var = str(cell.get("outputVar") or "").strip()
        if not _PARAM_IDENT_RE.match(out_var) or out_var in _SAFE_MATH_FUNCS or out_var in allowed_vars:
            return False, None, f"cells[{idx}].outputVar '{out_var}' is invalid or conflicts with a control"
        if out_var in cell_outputs:
            return False, None, f"duplicate cell outputVar '{out_var}'"
        cell_outputs.add(out_var)

    all_vars = allowed_vars | cell_outputs
    norm_cells: list[dict[str, Any]] = []
    deps_by_var: dict[str, set[str]] = {}
    for idx, cell in enumerate(raw_cells):
        cid = str(cell.get("id") or f"cell-{idx + 1}")[:40]
        out_var = str(cell["outputVar"]).strip()
        ok, clean_expr, err = _validate_math_expr(str(cell.get("expr") or ""), all_vars)
        if not ok:
            return False, None, f"cells[{idx}]: {err}"
        used_names = {
            node.id
            for node in ast.walk(ast.parse(_normalize_math_expr(clean_expr), mode="eval"))
            if isinstance(node, ast.Name) and node.id in cell_outputs
        }
        if out_var in used_names:
            return False, None, f"cells[{idx}] cannot self-reference '{out_var}'"
        deps_by_var[out_var] = used_names

        series_norm = None
        if isinstance(cell.get("series"), dict):
            ser = cell["series"]
            s_var = str(ser.get("varName") or "x").strip()
            if not _PARAM_IDENT_RE.match(s_var):
                return False, None, f"cells[{idx}].series.varName invalid"
            ok_s, clean_s_expr, err_s = _validate_math_expr(
                str(ser.get("expr") or ""), all_vars | {s_var}
            )
            if not ok_s:
                return False, None, f"cells[{idx}].series: {err_s}"
            try:
                x_min = float(ser["xMin"])
                x_max = float(ser["xMax"])
            except (KeyError, TypeError, ValueError):
                return False, None, f"cells[{idx}].series requires numeric xMin and xMax"
            if x_min >= x_max:
                return False, None, f"cells[{idx}].series must have xMin < xMax"
            series_norm = {
                "varName": s_var,
                "xMin": x_min,
                "xMax": x_max,
                "steps": max(8, min(80, int(ser.get("steps", 36)))),
                "expr": clean_s_expr,
                "label": str(ser.get("label") or "")[:48],
            }

        norm_cells.append(
            {
                "id": cid,
                "title": str(cell.get("title") or f"Cell {idx + 1}")[:64],
                "code": str(cell.get("code") or f"{out_var} = {clean_expr}")[:400],
                "outputVar": out_var,
                "expr": clean_expr,
                "unit": str(cell.get("unit") or "")[:16],
                "note": str(cell.get("note") or "")[:200],
                **({"series": series_norm} if series_norm else {}),
            }
        )

    # Verify DAG acyclicity via Kahn's algorithm
    in_deg = {v: len(deps) for v, deps in deps_by_var.items()}
    ready = [v for v, d in in_deg.items() if d == 0]
    visited = 0
    while ready:
        cur = ready.pop()
        visited += 1
        for other, deps in deps_by_var.items():
            if cur in deps:
                in_deg[other] -= 1
                if in_deg[other] == 0:
                    ready.append(other)
    if visited < len(deps_by_var):
        return False, None, "Reactive STEM Lab cells contain a circular dependency cycle"

    return (
        True,
        {
            "title": str(data.get("title") or "Reactive STEM Lab")[:80],
            "summary": str(data.get("summary") or "")[:240],
            "controls": norm_controls,
            "cells": norm_cells,
        },
        "",
    )


def _interactive_math_validator(raw: str) -> tuple[bool, Any, str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, None, f"Interactive Math Lab payload must be strict JSON: {exc}"
    if not isinstance(data, dict):
        return False, None, "Interactive Math Lab payload must be a JSON object"

    view = data.get("view")
    if not isinstance(view, dict):
        return False, None, "payload.view with x_min, x_max, y_min, y_max is required"
    norm_view: dict[str, float] = {}
    for k in ("x_min", "x_max", "y_min", "y_max"):
        try:
            v = float(view[k])
        except (KeyError, TypeError, ValueError):
            return False, None, f"view.{k} must be numeric"
        if not math.isfinite(v):
            return False, None, f"view.{k} must be finite"
        norm_view[k] = v
    if norm_view["x_min"] >= norm_view["x_max"] or norm_view["y_min"] >= norm_view["y_max"]:
        return False, None, "view min bounds must be strictly less than max bounds"

    raw_params = data.get("params") or []
    if not isinstance(raw_params, list) or len(raw_params) > 6:
        return False, None, "payload.params must be an array of at most 6 sliders"
    norm_params: list[dict[str, Any]] = []
    param_env: dict[str, float] = {"pi": math.pi, "e": math.e}
    for idx, p in enumerate(raw_params):
        if not isinstance(p, dict):
            return False, None, f"params[{idx}] must be an object"
        name = str(p.get("name") or "").strip()
        if not _PARAM_IDENT_RE.match(name) or name in {"x", "pi", "e"} or name in _SAFE_MATH_FUNCS:
            return False, None, f"params[{idx}].name '{name}' is invalid or reserved"
        if name in param_env:
            return False, None, f"duplicate parameter '{name}'"
        try:
            p_min = float(p["min"])
            p_max = float(p["max"])
            p_step = float(p.get("step", (p_max - p_min) / 100.0 or 0.1))
            p_init = float(p.get("initial", (p_min + p_max) / 2.0))
        except (KeyError, TypeError, ValueError):
            return False, None, f"params[{idx}] requires numeric min, max, initial"
        if p_min >= p_max or p_step <= 0:
            return False, None, f"params[{idx}] must satisfy min < max and step > 0"
        p_init = min(p_max, max(p_min, p_init))
        param_env[name] = p_init
        norm_params.append(
            {
                "name": name,
                "label": str(p.get("label") or name)[:40],
                "min": p_min,
                "max": p_max,
                "step": p_step,
                "initial": p_init,
            }
        )

    raw_funcs = data.get("functions") or []
    raw_vecs = data.get("vectors") or []
    raw_parametric = data.get("parametric") or []
    raw_polar = data.get("polar") or []
    raw_matrix = data.get("matrix")
    raw_vector_field = data.get("vector_field")
    if (
        not isinstance(raw_funcs, list)
        or not isinstance(raw_vecs, list)
        or not isinstance(raw_parametric, list)
        or not isinstance(raw_polar, list)
    ):
        return False, None, "functions, vectors, parametric, and polar must be arrays"
    has_extra_geometry = bool(
        raw_parametric
        or raw_polar
        or (isinstance(raw_matrix, dict) and raw_matrix.get("enabled", True))
        or (isinstance(raw_vector_field, dict) and raw_vector_field.get("enabled", True))
    )
    if len(raw_funcs) == 0 and len(raw_vecs) == 0 and not has_extra_geometry:
        return False, None, "Interactive Math Lab needs at least one function, curve, or vector"
    if len(raw_funcs) > 5 or len(raw_vecs) > 6 or len(raw_parametric) > 4 or len(raw_polar) > 4:
        return False, None, "at most 5 functions, 6 vectors, 4 parametric, and 4 polar curves are supported"

    allowed_func_vars = set(param_env.keys()) | {"x"}
    norm_funcs: list[dict[str, Any]] = []
    palette = ("cobalt", "amber", "teal", "rose", "purple")
    for idx, fn in enumerate(raw_funcs):
        if not isinstance(fn, dict):
            return False, None, f"functions[{idx}] must be an object"
        ok, clean_expr, err = _validate_math_expr(str(fn.get("expr") or ""), allowed_func_vars)
        if not ok:
            return False, None, f"functions[{idx}]: {err}"
        tree = ast.parse(_normalize_math_expr(clean_expr), mode="eval")
        has_finite = False
        for step_i in range(9):
            sample_x = norm_view["x_min"] + (norm_view["x_max"] - norm_view["x_min"]) * (step_i / 8.0)
            try:
                y_val = _eval_safe_ast(tree, {**param_env, "x": sample_x})
                if math.isfinite(y_val):
                    has_finite = True
                    break
            except Exception:
                continue
        if not has_finite:
            return False, None, f"functions[{idx}] '{clean_expr}' produced no finite values on view"
        color = str(fn.get("color") or palette[idx % len(palette)]).lower()
        if color not in _SAFE_MATH_COLORS:
            color = palette[idx % len(palette)]
        norm_funcs.append(
            {
                "expr": clean_expr,
                "label": str(fn.get("label") or f"f{idx + 1}(x) = {clean_expr}")[:64],
                "color": color,
            }
        )

    allowed_vec_vars = set(param_env.keys())
    norm_vecs: list[dict[str, Any]] = []
    for idx, vec in enumerate(raw_vecs):
        if not isinstance(vec, dict):
            return False, None, f"vectors[{idx}] must be an object"
        ok_x, expr_x, err_x = _validate_math_expr(
            str(vec.get("x") if vec.get("x") is not None else ""),
            allowed_vec_vars,
        )
        ok_y, expr_y, err_y = _validate_math_expr(str(vec.get("y") if vec.get("y") is not None else ""), allowed_vec_vars)
        if not ok_x or not ok_y:
            return False, None, f"vectors[{idx}]: {err_x or err_y}"
        color = str(vec.get("color") or palette[(idx + 1) % len(palette)]).lower()
        if color not in _SAFE_MATH_COLORS:
            color = palette[(idx + 1) % len(palette)]
        norm_vecs.append(
            {
                "x": expr_x,
                "y": expr_y,
                "label": str(vec.get("label") or f"v{idx + 1}")[:32],
                "color": color,
            }
        )

    result: dict[str, Any] = {
        "view": norm_view,
        "params": norm_params,
        "functions": norm_funcs,
        "vectors": norm_vecs,
    }
    tangent = data.get("tangent")
    if isinstance(tangent, dict) and tangent.get("enabled") and norm_funcs:
        f_idx = max(0, min(len(norm_funcs) - 1, int(tangent.get("func_index") or 0)))
        init_x = float(tangent.get("initial_x", (norm_view["x_min"] + norm_view["x_max"]) / 2.0))
        norm_tangent: dict[str, Any] = {
            "enabled": True,
            "func_index": f_idx,
            "initial_x": min(norm_view["x_max"], max(norm_view["x_min"], init_x)),
        }
        if isinstance(tangent.get("show_derivative"), bool):
            norm_tangent["show_derivative"] = tangent["show_derivative"]
        sec_h = tangent.get("secant_h")
        if isinstance(sec_h, (int, float)) and math.isfinite(float(sec_h)) and abs(float(sec_h)) > 1e-6:
            norm_tangent["secant_h"] = max(-5.0, min(5.0, float(sec_h)))
        result["tangent"] = norm_tangent

    integral = data.get("integral")
    if isinstance(integral, dict) and integral.get("enabled") and norm_funcs:
        f_idx = max(0, min(len(norm_funcs) - 1, int(integral.get("func_index") or 0)))
        a_val = float(integral.get("from", norm_view["x_min"] * 0.4))
        b_val = float(integral.get("to", norm_view["x_max"] * 0.4))
        norm_integral: dict[str, Any] = {
            "enabled": True,
            "func_index": f_idx,
            "from": a_val,
            "to": b_val,
        }
        riemann_rule = str(integral.get("riemann_rule") or "").lower()
        if riemann_rule in {"none", "left", "mid", "right", "trapezoid"}:
            norm_integral["riemann_rule"] = riemann_rule
        if integral.get("riemann_n") is not None:
            try:
                norm_integral["riemann_n"] = max(2, min(80, int(integral["riemann_n"])))
            except (TypeError, ValueError):
                pass
        result["integral"] = norm_integral

    # Optional v2 parametric curves: (x(t), y(t))
    if raw_parametric:
        norm_param_curves: list[dict[str, Any]] = []
        allowed_t_vars = set(param_env.keys()) | {"t"}
        for idx, pc in enumerate(raw_parametric):
            if not isinstance(pc, dict):
                return False, None, f"parametric[{idx}] must be an object"
            ok_x, x_expr, err_x = _validate_math_expr(str(pc.get("x_expr") or ""), allowed_t_vars)
            ok_y, y_expr, err_y = _validate_math_expr(str(pc.get("y_expr") or ""), allowed_t_vars)
            if not ok_x or not ok_y:
                return False, None, f"parametric[{idx}]: {err_x or err_y}"
            t_min = float(pc.get("t_min", 0.0))
            t_max = float(pc.get("t_max", 2.0 * math.pi))
            if not (math.isfinite(t_min) and math.isfinite(t_max)) or t_min >= t_max:
                return False, None, f"parametric[{idx}] must satisfy finite t_min < t_max"
            steps = max(16, min(240, int(pc.get("steps", 180))))
            color = str(pc.get("color") or palette[idx % len(palette)]).lower()
            if color not in _SAFE_MATH_COLORS:
                color = palette[idx % len(palette)]
            norm_param_curves.append(
                {
                    "x_expr": x_expr,
                    "y_expr": y_expr,
                    "t_min": t_min,
                    "t_max": t_max,
                    "steps": steps,
                    "label": str(pc.get("label") or f"({x_expr}, {y_expr})")[:64],
                    "color": color,
                }
            )
        result["parametric"] = norm_param_curves

    # Optional v2 polar curves: r(theta)
    if raw_polar:
        norm_polar_curves: list[dict[str, Any]] = []
        allowed_theta_vars = set(param_env.keys()) | {"theta"}
        for idx, pl in enumerate(raw_polar):
            if not isinstance(pl, dict):
                return False, None, f"polar[{idx}] must be an object"
            ok_r, r_expr, err_r = _validate_math_expr(str(pl.get("r_expr") or ""), allowed_theta_vars)
            if not ok_r:
                return False, None, f"polar[{idx}]: {err_r}"
            th_min = float(pl.get("theta_min", 0.0))
            th_max = float(pl.get("theta_max", 2.0 * math.pi))
            if not (math.isfinite(th_min) and math.isfinite(th_max)) or th_min >= th_max:
                return False, None, f"polar[{idx}] must satisfy finite theta_min < theta_max"
            steps = max(16, min(240, int(pl.get("steps", 180))))
            color = str(pl.get("color") or palette[(idx + 1) % len(palette)]).lower()
            if color not in _SAFE_MATH_COLORS:
                color = palette[(idx + 1) % len(palette)]
            norm_polar_curves.append(
                {
                    "r_expr": r_expr,
                    "theta_min": th_min,
                    "theta_max": th_max,
                    "steps": steps,
                    "label": str(pl.get("label") or f"r = {r_expr}")[:64],
                    "color": color,
                }
            )
        result["polar"] = norm_polar_curves

    # Optional v2 Taylor / Fourier series overlay
    series = data.get("series")
    if isinstance(series, dict) and series.get("enabled", True):
        kind = str(series.get("kind") or "taylor").lower()
        if kind not in {"taylor", "fourier"}:
            return False, None, "series.kind must be 'taylor' or 'fourier'"
        try:
            order = max(1, min(12, int(series.get("order", 5))))
        except (TypeError, ValueError):
            return False, None, "series.order must be an integer in 1..12"
        center = float(series.get("center", 0.0))
        if not math.isfinite(center):
            return False, None, "series.center must be finite"
        norm_series: dict[str, Any] = {
            "enabled": bool(series.get("enabled", True)),
            "kind": kind,
            "order": order,
            "center": center,
        }
        if norm_funcs:
            norm_series["func_index"] = max(0, min(len(norm_funcs) - 1, int(series.get("func_index") or 0)))
        if series.get("expr"):
            ok_s, clean_s, err_s = _validate_math_expr(str(series["expr"]), allowed_func_vars)
            if not ok_s:
                return False, None, f"series.expr: {err_s}"
            norm_series["expr"] = clean_s
        color = str(series.get("color") or "rose").lower()
        norm_series["color"] = color if color in _SAFE_MATH_COLORS else "rose"
        if series.get("label"):
            norm_series["label"] = str(series["label"])[:64]
        result["series"] = norm_series

    # Optional v2 2x2 matrix linear transform
    if isinstance(raw_matrix, dict) and raw_matrix.get("entries") is not None:
        entries = raw_matrix.get("entries")
        if (
            not isinstance(entries, list)
            or len(entries) != 2
            or not all(isinstance(row, list) and len(row) == 2 for row in entries)
        ):
            return False, None, "matrix.entries must be a 2x2 array"
        norm_entries: list[list[str]] = []
        for r_i in range(2):
            row_out: list[str] = []
            for c_i in range(2):
                ok_e, clean_e, err_e = _validate_math_expr(str(entries[r_i][c_i]), allowed_vec_vars)
                if not ok_e:
                    return False, None, f"matrix.entries[{r_i}][{c_i}]: {err_e}"
                row_out.append(clean_e)
            norm_entries.append(row_out)
        result["matrix"] = {
            "enabled": bool(raw_matrix.get("enabled", True)),
            "entries": norm_entries,
            "show_grid": bool(raw_matrix.get("show_grid", True)),
            "show_eigenvectors": bool(raw_matrix.get("show_eigenvectors", True)),
            "label": str(raw_matrix.get("label") or "A")[:48],
        }

    # Optional v2 2D vector field (capped at 11x11 = 121 arrows)
    if isinstance(raw_vector_field, dict) and (raw_vector_field.get("dx_expr") or raw_vector_field.get("dy_expr")):
        allowed_vf_vars = set(param_env.keys()) | {"x", "y"}
        ok_dx, dx_expr, err_dx = _validate_math_expr(str(raw_vector_field.get("dx_expr") or ""), allowed_vf_vars)
        ok_dy, dy_expr, err_dy = _validate_math_expr(str(raw_vector_field.get("dy_expr") or ""), allowed_vf_vars)
        if not ok_dx or not ok_dy:
            return False, None, f"vector_field: {err_dx or err_dy}"
        grid_n = max(5, min(11, int(raw_vector_field.get("grid", 9))))
        color = str(raw_vector_field.get("color") or "amber").lower()
        result["vector_field"] = {
            "enabled": bool(raw_vector_field.get("enabled", True)),
            "dx_expr": dx_expr,
            "dy_expr": dy_expr,
            "grid": grid_n,
            "color": color if color in _SAFE_MATH_COLORS else "amber",
            "label": str(raw_vector_field.get("label") or "F(x,y)")[:48],
        }

    return True, result, ""


def core_visualizers() -> tuple[VisualizerPlugin, ...]:
    return (
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="svg",
                display_name="SVG",
                description="Precise explanatory illustrations and custom diagrams.",
                subjects=["general"],
                intents=["explain", "illustrate", "compare"],
                native_renderer="svg",
                payload_format="image/svg+xml",
                language_tag="svg",
                core=True,
                priority=10,
                prompt=_GENERAL
                + """

Return one well-formed raw <svg> element with xmlns and camel-case viewBox.
Use a transparent background and the host classes t/th/ts, box, arr, leader,
and c-gray/c-blue/c-teal/c-coral/c-purple/c-green/c-amber/c-red. Do not hardcode
text colors. Include <title> and <desc>. Calculate positions before drawing;
no labels, boxes or arrows may overlap or leave the viewBox.
Every <text> MUST carry class t/th/ts, sit inside a c-* group, or set
fill="var(--foreground)" (never omit fill, never use #000/black, and never rely
on <style> blocks, which the standalone sanitizer strips). Split single-line
<text> longer than 16 CJK chars or 30 ASCII chars using <tspan x="..." dy="1.2em">.
""",
            ),
            origin="core",
            validator=_text_validator("svg"),
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="interactive_math",
                display_name="Interactive Math Lab",
                description=(
                    "Declarative interactive Cartesian math playground with parameter sliders, "
                    "draggable derivative tangent, definite integral shading, and 2D vectors."
                ),
                subjects=["mathematics", "physics", "statistics"],
                intents=["explore", "graph", "interact", "derive"],
                native_renderer="interactive_math",
                payload_format="application/vnd.deeptutor.mathlab+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=15,
                prompt=_GENERAL
                + """

Return strict JSON matching this shape:
{
  "view": {"x_min": -5, "x_max": 5, "y_min": -3, "y_max": 5},
  "params": [{"name": "a", "label": "Amplitude a", "min": -3, "max": 3, "step": 0.1, "initial": 1.0}],
  "functions": [{"expr": "a * sin(x)", "label": "f(x) = a·sin(x)", "color": "cobalt"}],
  "tangent": {"enabled": true, "func_index": 0, "initial_x": 1.0},
  "integral": {"enabled": false, "func_index": 0, "from": 0, "to": 3.14},
  "vectors": []
}

Allowed math functions: sin, cos, tan, asin, acos, atan, sinh, cosh, tanh, exp, log, ln, sqrt, abs, floor, ceil; constants pi, e; variable x and declared parameter names.
""",
            ),
            origin="core",
            validator=_interactive_math_validator,
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="mermaid",
                display_name="Mermaid",
                description="Structured flows, sequences, states, classes, ERDs and timelines.",
                subjects=["general", "computer_science"],
                intents=["structure", "flow", "sequence"],
                native_renderer="mermaid",
                payload_format="text/vnd.mermaid",
                language_tag="mermaid",
                core=True,
                priority=20,
                prompt=_GENERAL
                + """

Return valid Mermaid DSL only. Pick the semantically correct diagram keyword.
Use stable ASCII node IDs, short labels, and avoid reserved words as IDs. Prefer
top-to-bottom layout for explanations and left-to-right for short processes.
""",
            ),
            origin="core",
            validator=_text_validator("mermaid"),
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="mindmap",
                display_name="Mind map",
                description="Hierarchical topics and relationships rendered by Mermaid.",
                subjects=["general"],
                intents=["structure", "outline", "explain"],
                native_renderer="mermaid",
                payload_format="text/vnd.mermaid",
                language_tag="mermaid",
                core=True,
                priority=25,
                prompt=_GENERAL
                + """

Return valid Mermaid mindmap DSL only. The first non-empty line must be
`mindmap`, followed by exactly one root node and at least one child branch.
Indent each hierarchy level consistently, keep labels short, and do not use
Markdown fences, arrows, or flowchart node syntax.
""",
            ),
            origin="core",
            validator=_text_validator("mindmap"),
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="chartjs",
                display_name="Chart.js",
                description="Standard quantitative charts rendered from strict JSON.",
                subjects=["statistics", "general"],
                intents=["compare", "trend", "distribution"],
                native_renderer="chartjs",
                payload_format="application/vnd.chartjs+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=30,
                prompt=_GENERAL
                + """

Return one strict JSON Chart.js configuration with type, data and options.
Never include functions, comments, undefined, single-quoted strings or trailing
commas. Choose a chart type that matches the comparison and label every series.
""",
            ),
            origin="core",
            validator=_json_visualization_validator("chartjs"),
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="html",
                display_name="Interactive HTML",
                description="Self-contained interactive lessons, steppers and simulations.",
                subjects=["general"],
                intents=["interact", "simulate", "practice"],
                native_renderer="html",
                payload_format="text/html",
                language_tag="html",
                core=True,
                priority=40,
                prompt=_GENERAL
                + """

Return ONE self-contained HTML5 document (`<!doctype html>`..`</html>`) for an offline null-origin sandbox (NO external CDNs, NO Google Fonts, NO eval/new Function).
For math/geometry/physics/probability coordinate diagrams, PREFER a compact `lucern.geom.v1` / `lucern.physics.v1` JSON object instead of raw HTML/SVG: `{"geom_template_id":"<motherboard_id>","params":{...},"lang":"zh|en"}` — core 2D/3D IDs include `mb_triangle_sss_altitude`, `mb_circle_chord_tangent`, `mb_ellipse_affine_circle`, `mb_riemann_definite_integral`, `mb_pyramid_dihedral_angle`, `mb_cube_three_point_section`, `mb_normal_distribution_sigma`; SymPy-verified physics primitives include `phys_incline_fbd(m,theta_deg,mu)`, `phys_pulley_rope(mode:atwood|table_pulley|incline_pulley,m1,m2,theta_deg,mu)`, `phys_spring_oscillator(k,m,amplitude,x)`, `phys_basic_circuit(topology:dc_series|dc_parallel|rc_circuit|rlc_series,emf,r_internal,R,R2)`, `phys_em_field_particle(mode:magnetic_cyclotron|electric_deflection,q,m,v0,B)`, `phys_optics_lens_refraction(mode:convex_lens|concave_lens|snell_refraction,f,u,h)` — or full `{"schema_version":"lucern.geom.v1",...}`; keep `<think>` brief so JSON never truncates.
KaTeX (`$...$`, `$$...$$`) and Lucern Visualizer Kit v2 are auto-injected with `<html lang="zh-CN|en" data-register="paper|blueprint|instrument|editorial">`.

Minimal 8-marker Kit (zero boilerplate JS for steppers):
1. `data-register`: `paper` (math/concepts), `blueprint` (systems), `instrument` (metrics), `editorial` (comparisons).
2. `data-s="N"` in `<figure class="ve-steps">` + `<ol class="ve-cap"><li>...</li></ol>` (host adds controls).
3. `.ve-at` + `data-s`: transient step mark.
4. `.ve-vals`: `<text data-s="N">` swapped per step at same `(x,y)`.
5. `data-ref="key"`: linked formula/SVG/prose highlight (`<span class="ve-ref" data-ref="k">`).
6. `.ve-dim`: dimension line (`path.ext`, `path.ln`, `<text>`).
7. `.ve-tok`: moving dot (`<circle class="ve-tok" data-s="N" r="5" style="offset-path:path('...')"/>`).
8. `.fig-n`: auto figure number inside `<figcaption>`.

Hard rules:
- Use kit CSS vars (`--bg`, `--surface`, `--text`, `--text-dim`, `--accent`, `--border`) or SVG classes (`t/th/ts`, `ve-n/ve-e/ve-el`, `c-*`). Never omit fill/class on SVG `<text>`.
- Canvas 2D: ALWAYS pass two finite numeric arguments to `ctx.moveTo(x, y)` and `ctx.lineTo(x, y)` (never single point arrays/objects) and call `ctx.beginPath()` before stroke/fill.
- Inside KaTeX math, write `&lt;` or `\\lt` instead of raw `<t`/`<n`/`x<y`.
- No `min-height:100vh` on `body`. Wrap wide SVG/tables/code in `.frame`/`.ve-table`/`<pre>`.
- Anti-Slop: NO violet/neon gradients, NO `backdrop-filter`, NO emoji bullets, NO `Inter`/`Roboto`/`SimSun`-only fonts.
- You may call `sendPrompt("short follow-up")` on a button.
""",
            ),
            origin="core",
            validator=_text_validator("html"),
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="manim_video",
                display_name="Manim animation",
                description="Server-rendered mathematical animation.",
                subjects=["mathematics"],
                intents=["animate", "derive"],
                render_target="artifact",
                native_renderer="math_animator",
                payload_format="video/mp4",
                language_tag="python",
                agentic=False,
                core=True,
                priority=200,
                prompt="Rendered by the dedicated Manim artifact pipeline.",
            ),
            origin="core",
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="manim_image",
                display_name="Manim storyboard",
                description="Server-rendered mathematical storyboard image.",
                subjects=["mathematics"],
                intents=["storyboard", "derive"],
                render_target="artifact",
                native_renderer="math_animator",
                payload_format="image/png",
                language_tag="python",
                agentic=False,
                core=True,
                priority=210,
                prompt="Rendered by the dedicated Manim artifact pipeline.",
            ),
            origin="core",
        ),
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="reactive_notebook",
                display_name="Reactive STEM Lab",
                description=(
                    "Marimo-inspired zero-Docker browser reactive notebook with linked "
                    "parameter sliders, DAG cell re-evaluation, and live STEM plots."
                ),
                subjects=["mathematics", "physics", "statistics", "computer_science", "economics"],
                intents=["simulate", "experiment", "explore", "derive"],
                native_renderer="reactive_notebook",
                payload_format="application/vnd.deeptutor.reactive-notebook+json",
                payload_kind="json",
                language_tag="json",
                core=True,
                priority=18,
                prompt=_GENERAL
                + """

Return strict JSON for a Marimo-style reactive STEM notebook:
{"title":"...", "summary":"...",
 "controls":[{"name":"n","label":"Sample size","min":10,"max":500,"step":10,"initial":100}],
 "cells":[{"id":"c1","title":"Standard Error","code":"se = sigma / sqrt(n)","outputVar":"se","expr":"sigma / sqrt(n)"}]}
Keep cell expressions deterministic and cycle-free using only controls and upstream outputVar identifiers.
""",
            ),
            origin="core",
            validator=_reactive_notebook_validator,
        ),
    )


def bundled_visualizers() -> tuple[VisualizerPlugin, ...]:
    return (
        VisualizerPlugin(
            manifest=VisualizerManifest(
                id="geogebra",
                display_name="GeoGebra",
                description=(
                    "Interactive geometry, functions, calculus, vectors and coordinate models."
                ),
                subjects=["mathematics", "physics"],
                intents=["construct", "explore", "prove", "graph"],
                native_renderer="geogebra",
                payload_format="application/vnd.geogebra.commands+json",
                payload_kind="json",
                language_tag="json",
                core=False,
                default_installed=False,
                priority=90,
                prompt=_GENERAL
                + """

Return strict JSON with this shape:
{"app_name":"geometry","commands":["A=(0,0)","..."],
 "view":{"x_min":-6,"x_max":6,"y_min":-4,"y_max":4}}

Use app_name geometry for constructions, graphing for functions, and 3d only
when three-dimensional manipulation is essential. Each command is one English
GeoGebra command with explicit labels. Build dependent objects from independent
draggable points so the construction remains mathematically meaningful when
manipulated. Include the requested givens, constraints, key derived objects,
measurements and concise captions. SetColor uses integer RGB components such as
SetColor[A,31,119,180], never CSS or hex colors. Use SetLineThickness,
SetPointSize, SetLabelVisible and SetLabelMode sparingly to make the teaching
focus obvious. Choose view bounds
that contain the whole construction with margin. Never fake a diagram with
unrelated fixed coordinates when a dependent construction is possible.
Use Text only with Text[<object>, <point>],
Text[<object>, <point>, <boolean>], or
Text[<object>, <point>, <boolean>, <boolean>]. A point must be one argument;
for computed coordinates write Text["$x^2$", ((a+b)/2, a+b+0.8)], never
Text["$x^2$", (a+b)/2, a+b+0.8]. Keep LaTeX dollar delimiters balanced and set
the substitution and LaTeX-formula booleans explicitly when using the
four-argument form.
""",
            ),
            origin="bundled",
            validator=_geogebra_validator,
        ),
    )


__all__ = ["bundled_visualizers", "core_visualizers"]
