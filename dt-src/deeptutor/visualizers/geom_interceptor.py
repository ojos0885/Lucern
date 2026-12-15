"""Chat ``visualizer="html"`` interceptor for ``lucern.geom.v1`` scenes and 35 motherboards.

Triggers ONLY when the stripped payload is a JSON object declaring
``"schema_version": "lucern.geom.v1"``, ``"geom_template_id"``, or ``"motherboard_id"``.
Normal HTML documents pass through 100% untouched.

Implements:
- <= 2 round actionable geometric diagnostics (node ID, op, discriminant/residual, fix hint)
- Round >= 3 Honest Degradation warm-paper card (0 ``<svg>`` tags, ``data-honest-degradation="true"``)
"""

from __future__ import annotations

from dataclasses import dataclass
import difflib
import html as html_lib
import json
import math
import re
from typing import Any, Final
import xml.etree.ElementTree as ET

from deeptutor.learning.atlas.kit_v2.geom_aesthetic_linter import (
    AestheticLintReport,
    lint_svg_aesthetics,
)
from deeptutor.learning.atlas.kit_v2.geom_html_host import render_geom_scene_html
from deeptutor.learning.atlas.kit_v2.geom_motherboards import (
    EXTENDED_MOTHERBOARD_IDS,
    LIST_MOTHERBOARD_IDS,
    instantiate_motherboard,
    resolve_physics_primitive_id,
)
from deeptutor.learning.atlas.kit_v2.geom_physics_primitives import (
    build_physics_diagram_html,
    render_physics_primitive_svg,
)
from deeptutor.learning.atlas.kit_v2.geom_schema import validate_geom_scene
from deeptutor.learning.atlas.kit_v2.geom_solver import (
    SolvedScene,
    solve_scene,
    verify_scene_invariants,
)
from deeptutor.learning.atlas.kit_v2.geom_spatial3d import render_spatial3d_enhanced_svg
from deeptutor.learning.atlas.kit_v2.geom_sympy_verifier import (
    SymPyVerificationResult,
    verify_and_repair_geom_scene,
    verify_and_repair_physics_spec,
)
from deeptutor.learning.atlas.kit_v2.svg_compiler import compile_scene_to_svg
from deeptutor.utils.json_parser import parse_json_response, strip_thinking_blocks

_FENCE_RE: Final[re.Pattern[str]] = re.compile(
    r"^\s*```(?:json)?\s*\n?([\s\S]*?)\n?```\s*$", re.IGNORECASE
)
_TRAILING_COMMA_RE: Final[re.Pattern[str]] = re.compile(r",(\s*[}\]])")
_W3C_SVG_XMLNS_RE: Final[re.Pattern[str]] = re.compile(
    r"""(?<=\s)xmlns(?::xlink)?\s*=\s*(?:"https?://www\.w3\.org/(?:2000/svg|1999/xlink)"|'https?://www\.w3\.org/(?:2000/svg|1999/xlink)')""",
    re.IGNORECASE,
)
_FORBIDDEN_TOKEN_RE: Final[re.Pattern[str]] = re.compile(
    r"\$|\beval\s*\(|\bnew\s+Function\b|feturbulence|<select\b|#FFDD00|https?://"
    r"|violet|indigo|purple|fuchsia|#a855f7|#8b5cf6|#7c3aed|#9333ea",
    re.IGNORECASE,
)
_EMOJI_RE: Final[re.Pattern[str]] = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
_RAW_BLOCKS_RE: Final[re.Pattern[str]] = re.compile(
    r"<(script|style)\b[^>]*>[\s\S]*?</\1>", re.IGNORECASE
)
_GEOM_KEY_HINT_RE: Final[re.Pattern[str]] = re.compile(
    r'"(?:schema_version|geom_template_id|motherboard_id|physics_primitive)"'
)

_HONEST_CSS: Final[str] = (
    ":root{--bg:#f7f5f0;--surface:#ffffff;--text:#1e1b18;--text-2:#575049;--text-dim:#6e665d;"
    "--border:#e3ddd1;--accent:#a84b18;--accent-dim:#f3e7dc;--risk:#b83c32;--ok:#2a7b4f;}"
    "@media (prefers-color-scheme:dark){:root:not([data-theme=\"light\"]){"
    "--bg:#161412;--surface:#201d1a;--text:#efeae2;--text-2:#b5ada3;--text-dim:#9e968c;"
    "--border:#36312c;--accent:#e0834f;--accent-dim:#3a261c;--risk:#e87066;--ok:#5cc288;}}"
    "html,body{margin:0;overflow-x:hidden;overflow-y:auto}"
    "body{padding:14px;background:var(--bg);color:var(--text);font:400 14px/1.55 system-ui,-apple-system,sans-serif}"
    ".kit-card{max-width:44rem;margin:0 auto;background:var(--surface);border:1px solid var(--border);"
    "border-radius:10px;padding:18px 20px;display:grid;gap:12px}"
    ".hd-head{display:flex;flex-wrap:wrap;align-items:center;gap:8px}"
    ".hd-badge{display:inline-flex;align-items:center;padding:2px 9px;border-radius:999px;"
    "font-size:12px;font-weight:600;background:var(--accent-dim);color:var(--accent);border:1px solid var(--border)}"
    ".hd-title{margin:0;font-size:16px;font-weight:600;color:var(--text)}"
    ".hd-sub{margin:0;font-size:13px;color:var(--text-2)}"
    ".hd-diag{padding:10px 12px;border-radius:8px;border:1px solid var(--border);background:var(--bg);"
    "font-family:ui-monospace,Consolas,monospace;font-size:12.5px;color:var(--risk);white-space:pre-wrap;word-break:break-word}"
    ".hd-list{margin:0;padding-left:20px;display:grid;gap:6px;font-size:13px;color:var(--text-2)}"
)


@dataclass(frozen=True, slots=True)
class GeomInterceptResult:
    """Outcome of checking/compiling a ``lucern.geom.v1``, ``lucern.physics.v1``, or motherboard JSON payload."""

    intercepted: bool
    report: Any = None
    motherboard_id: str | None = None
    honest_degradation: bool = False


@dataclass(frozen=True, slots=True)
class VerifiedDiagramOutput:
    """Result of full closed-loop compilation: SymPy verify -> SVG compile -> Aesthetic lint."""

    ok: bool
    svg: str = ""
    html: str = ""
    readouts: tuple[dict[str, Any], ...] = ()
    motherboard_id: str | None = None
    sympy_result: SymPyVerificationResult | None = None
    aesthetic_report: AestheticLintReport | None = None
    error: str = ""
    diagnostics: tuple[dict[str, Any], ...] = ()


def _strip_reasoning_and_fence(raw: str) -> str:
    cleaned, _ = strip_thinking_blocks(raw or "")
    s = cleaned.strip()
    if not s or s.lstrip().startswith("<"):
        return s
    m = _FENCE_RE.match(s)
    if m:
        return m.group(1).strip()
    fence_m = re.search(r"```(?:json)?\s*\n?([\s\S]*?)\n?```", s, re.IGNORECASE)
    if fence_m:
        inner = fence_m.group(1).strip()
        if inner.startswith("{"):
            return inner
    return s


def _parse_geom_candidate_json(raw: str) -> tuple[dict[str, Any] | None, str | None]:
    """Parse JSON candidate preserving valid string literals; trailing-comma regex is fallback only."""
    stripped = _strip_reasoning_and_fence(raw)
    if not stripped or stripped.lstrip().startswith("<"):
        return None, None

    if not stripped.lstrip().startswith("{"):
        return None, None

    # 1. Strict json.loads first (never corrupts ',}' or ',]' inside string literals)
    try:
        parsed = json.loads(stripped)
        if isinstance(parsed, dict):
            return parsed, None
        return None, None
    except (json.JSONDecodeError, TypeError) as strict_err:
        first_err = str(strict_err)

    # 2. Try authoritative parse_json_response on stripped payload (handles minor escapes)
    try:
        parsed_fallback = parse_json_response(stripped, fallback=None)
        if isinstance(parsed_fallback, dict):
            return parsed_fallback, None
    except Exception:
        pass

    # 3. Trailing-comma normalization ONLY as fallback after strict parsing fails
    no_trailing = _TRAILING_COMMA_RE.sub(r"\1", stripped)
    if no_trailing != stripped:
        try:
            parsed_tc = json.loads(no_trailing)
            if isinstance(parsed_tc, dict):
                return parsed_tc, None
        except (json.JSONDecodeError, TypeError) as tc_err:
            return None, f"Invalid JSON syntax: {tc_err}"

    if _GEOM_KEY_HINT_RE.search(stripped):
        return None, f"Invalid JSON syntax in geometry payload: {first_err}"
    return None, None


def _has_geom_trigger_key(obj: dict[str, Any]) -> bool:
    sv = obj.get("schema_version")
    return (
        sv in ("lucern.geom.v1", "lucern.physics.v1", "lucern.diagram.v1")
        or "geom_template_id" in obj
        or "motherboard_id" in obj
        or "physics_primitive" in obj
    )


def is_geom_v1_json_candidate(raw: str) -> bool:
    """Return True iff *raw* is a ``lucern.geom.v1`` or motherboard JSON candidate."""
    obj, parse_err = _parse_geom_candidate_json(raw)
    if obj is not None:
        return _has_geom_trigger_key(obj)
    return parse_err is not None


def _sanitize_text_for_html(val: str) -> str:
    s = str(val or "").replace("$", "").replace("^", "")
    s = re.sub(r"https?://", "", s, flags=re.IGNORECASE)
    s = _EMOJI_RE.sub("", s)
    return html_lib.escape(s, quote=True)


def _diagnose_undefined_node(
    nid: str,
    node_spec: dict[str, Any],
    sol: SolvedScene,
) -> str:
    op = str(node_spec.get("op") or "unknown")
    if op == "intersect_cc":
        c1 = sol.nodes.get(str(node_spec.get("c1") or ""))
        c2 = sol.nodes.get(str(node_spec.get("c2") or ""))
        if c1 and c2 and c1.state == "ok" and c2.state == "ok":
            d = math.hypot(c2.x - c1.x, c2.y - c1.y)
            r_sum = c1.r + c2.r
            r_diff = abs(c1.r - c2.r)
            if d > r_sum:
                return (
                    f"NODE '{nid}' (intersect_cc): circles do not intersect because center distance "
                    f"d={d:.2f} > r1+r2={r_sum:.2f} (triangle/circle constraint infeasible). "
                    f"Reduce distance or increase radii so {r_diff:.2f} <= d <= {r_sum:.2f}."
                )
            if d < r_diff:
                return (
                    f"NODE '{nid}' (intersect_cc): one circle is strictly inside the other "
                    f"(d={d:.2f} < |r1-r2|={r_diff:.2f}). Adjust radii or separation so d >= {r_diff:.2f}."
                )
            if d < 1e-9:
                return (
                    f"NODE '{nid}' (intersect_cc): circles are concentric (d=0.00). "
                    f"Separate circle centers so 0 < d <= {r_sum:.2f}."
                )
    elif op == "intersect_cl":
        circ = sol.nodes.get(str(node_spec.get("circle") or ""))
        pa = sol.nodes.get(str(node_spec.get("a") or ""))
        pb = sol.nodes.get(str(node_spec.get("b") or ""))
        if circ and pa and pb and circ.state == "ok" and pa.state == "ok" and pb.state == "ok":
            dx, dy = pb.x - pa.x, pb.y - pa.y
            ln = math.hypot(dx, dy)
            if ln > 1e-12:
                dist = abs((pa.x - circ.x) * dy - (pa.y - circ.y) * dx) / ln
                disc = circ.r * circ.r - dist * dist
                return (
                    f"NODE '{nid}' (intersect_cl): line misses circle (discriminant={disc:.4f} < 0, "
                    f"center-to-line dist={dist:.2f} > r={circ.r:.2f}). "
                    f"Move line within distance r={circ.r:.2f} or enlarge radius."
                )
    elif op == "tangent_points":
        circ = sol.nodes.get(str(node_spec.get("circle") or ""))
        pf = sol.nodes.get(str(node_spec.get("from") or ""))
        if circ and pf and circ.state == "ok" and pf.state == "ok":
            d = math.hypot(pf.x - circ.x, pf.y - circ.y)
            return (
                f"NODE '{nid}' (tangent_points): point '{node_spec.get('from')}' lies inside circle "
                f"(d={d:.2f} < r={circ.r:.2f}). Move point outside circle so d >= {circ.r:.2f}."
            )
    elif op == "intersect_ll":
        return (
            f"NODE '{nid}' (intersect_ll): lines are parallel or coincident (determinant near 0). "
            f"Adjust line endpoints so directions are non-parallel."
        )
    elif op in ("foot_perp", "circumcenter", "incenter", "orthocenter"):
        return (
            f"NODE '{nid}' ({op}): degenerate/collinear input points. "
            f"Ensure reference triangle vertices are non-collinear."
        )
    elif op in ("section_poly", "plane_3pt", "point3_on_edge"):
        return (
            f"NODE '{nid}' ({op}): plane/point construction is degenerate or misses the 3D mesh. "
            f"Check that the 3 plane points are non-collinear and intersect the polyhedron."
        )
    return (
        f"NODE '{nid}' ({op}): geometric constraint failed (state=undefined). "
        f"Check upstream parameter bounds and non-degeneracy conditions."
    )


def _check_red_lines_html(doc: str) -> str | None:
    if len(doc.encode("utf-8")) >= 65_536:
        return f"Compiled HTML exceeds 65,536 bytes ({len(doc.encode('utf-8'))} B)."
    stripped = _W3C_SVG_XMLNS_RE.sub("", doc)
    m = _FORBIDDEN_TOKEN_RE.search(stripped) or _EMOJI_RE.search(stripped)
    if m:
        return f"Compiled HTML contains forbidden token {m.group(0)!r}."
    visible_html = _RAW_BLOCKS_RE.sub("", stripped)
    if "^" in visible_html:
        return "Compiled HTML contains bare '^' in visible HTML text."
    return None


def _build_honest_degradation_html(
    diagnostic: str,
    *,
    lang: str,
    mb_id: str | None = None,
) -> str:
    eff_lang = "en" if str(lang or "zh").strip().lower().startswith("en") else "zh"
    html_lang = "en" if eff_lang == "en" else "zh-CN"
    safe_diag = _sanitize_text_for_html(diagnostic)
    safe_mb = _sanitize_text_for_html(mb_id) if mb_id else ""

    if eff_lang == "en":
        title = "Geometric Constraints Cannot Be Satisfied"
        badge = "Honest Degradation (Unconstructible)"
        subtitle = (
            f"Template {safe_mb} failed geometric consistency after multiple repair attempts. "
            "No approximate or fabricated SVG is rendered."
            if safe_mb
            else "The submitted geometric specification has conflicting constraints. "
            "No approximate or fabricated SVG is rendered."
        )
        diag_label = "Detected Constraint Conflict"
        steps = (
            "Verify triangle inequalities (a + b > c) and positive radii / distances.",
            "For circle-line or circle-circle intersections, ensure discriminant >= 0 and |r1 - r2| <= d <= r1 + r2.",
            "Ensure node dependencies form a DAG with <= 160 nodes and finite parameters.",
            "Adjust conflicting parameters and resubmit a valid construction.",
        )
    else:
        title = "几何约束不可满足（诚实降级）"
        badge = "诚实降级 · 拒绝伪造图形"
        subtitle = (
            f"母版 {safe_mb} 在多轮自动修复后仍存在几何冲突，系统拒绝生成虚假示意图。"
            if safe_mb
            else "提交的几何约束存在数值或拓扑冲突，系统拒绝生成虚假示意图。"
        )
        diag_label = "冲突诊断详情"
        steps = (
            "检查三角形三边关系（a + b > c）及半径、长度等正定条件。",
            "检查圆与直线/圆与圆相交判别式（discriminant >= 0 且 |r1 - r2| <= d <= r1 + r2）。",
            "确认节点依赖图为无环 DAG，节点数 <= 160 且所有参数有限。",
            "修正上述冲突参数后重新提交构造请求。",
        )

    items_html = "".join(f"<li>{_sanitize_text_for_html(step)}</li>" for step in steps)
    doc = (
        f"<!doctype html>\n"
        f'<html lang="{html_lang}" data-register="paper">\n'
        f"<head>\n"
        f'<meta charset="UTF-8">\n'
        f'<meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
        f"<title>{_sanitize_text_for_html(title)}</title>\n"
        f"<style>{_HONEST_CSS}</style>\n"
        f"</head>\n"
        f'<body>\n'
        f'<main class="kit-card" data-honest-degradation="true">\n'
        f'<header class="hd-head"><h1 class="hd-title">{_sanitize_text_for_html(title)}</h1>'
        f'<span class="hd-badge">{_sanitize_text_for_html(badge)}</span></header>\n'
        f'<p class="hd-sub">{subtitle}</p>\n'
        f'<section aria-label="{_sanitize_text_for_html(diag_label)}">'
        f'<div class="hd-diag">{safe_diag}</div></section>\n'
        f'<ol class="hd-list">{items_html}</ol>\n'
        f"</main>\n"
        f"</body>\n"
        f"</html>"
    )
    return doc


def _extract_physics_request(obj: dict[str, Any]) -> tuple[str | None, dict[str, Any], dict[str, Any], str | None]:
    """Return ``(primitive_id, params, claimed, title)`` if *obj* targets one of the 6 physics primitives."""
    raw_prim = obj.get("physics_primitive") or obj.get("primitive")
    if not raw_prim:
        tpl = str(obj.get("geom_template_id") or obj.get("motherboard_id") or "").strip()
        if tpl:
            raw_prim = resolve_physics_primitive_id(tpl)
    prim = resolve_physics_primitive_id(str(raw_prim or ""))
    if prim is None:
        return None, {}, {}, None
    params = obj.get("params") if isinstance(obj.get("params"), dict) else {}
    claimed = obj.get("claimed") if isinstance(obj.get("claimed"), dict) else {}
    title_raw = obj.get("title") or obj.get("title_zh") or obj.get("title_en")
    title = str(title_raw).strip() if isinstance(title_raw, str) and title_raw.strip() else None
    return prim, dict(params), dict(claimed), title


def _compile_physics_verified(
    prim: str,
    params: dict[str, Any],
    claimed: dict[str, Any],
    title: str | None,
    *,
    theme: str,
    eff_lang: str,
    mb_id: str | None,
) -> VerifiedDiagramOutput:
    """Run SymPy physics verification -> SVG render -> dual-theme Aesthetic Linter -> HTML host."""
    sym_res = verify_and_repair_physics_spec(prim, params, claimed=claimed)
    if not sym_res.ok or sym_res.corrected_payload is None:
        return VerifiedDiagramOutput(
            ok=False,
            motherboard_id=mb_id or prim,
            sympy_result=sym_res,
            error=sym_res.format_diagnostic_summary(),
            diagnostics=tuple(sym_res.diagnostics),
        )
    verified_params = sym_res.corrected_payload
    svg_light_raw, readouts = render_physics_primitive_svg(prim, verified_params, theme="light", lang=eff_lang, title=title)
    svg_dark_raw, _ = render_physics_primitive_svg(prim, verified_params, theme="dark", lang=eff_lang, title=title)

    lint_light = lint_svg_aesthetics(svg_light_raw, theme="light", auto_fix=True)
    lint_dark = lint_svg_aesthetics(svg_dark_raw, theme="dark", auto_fix=True)
    active_lint = lint_dark if str(theme).strip().lower() == "dark" else lint_light
    if not (lint_light.ok and lint_dark.ok):
        bad_lint = lint_light if not lint_light.ok else lint_dark
        unfixed = [iss.message for iss in bad_lint.issues if not iss.fixed][:3]
        return VerifiedDiagramOutput(
            ok=False,
            motherboard_id=mb_id or prim,
            sympy_result=sym_res,
            aesthetic_report=active_lint,
            error="Physics SVG aesthetic linter failed: " + ("; ".join(unfixed) or str(bad_lint.metrics)),
        )

    html_doc = build_physics_diagram_html(
        prim,
        verified_params,
        lang=eff_lang,
        title=title,
        svg_light_override=lint_light.svg,
        svg_dark_override=lint_dark.svg,
        readouts_override=readouts,
    )
    red_err = _check_red_lines_html(html_doc)
    if red_err:
        return VerifiedDiagramOutput(
            ok=False,
            motherboard_id=mb_id or prim,
            sympy_result=sym_res,
            aesthetic_report=active_lint,
            error=red_err,
        )
    return VerifiedDiagramOutput(
        ok=True,
        svg=active_lint.svg,
        html=html_doc,
        readouts=tuple(readouts),
        motherboard_id=mb_id or prim,
        sympy_result=sym_res,
        aesthetic_report=active_lint,
    )


def _normalize_llm_geom_scene(
    scene: dict[str, Any],
    constraints: list[dict[str, Any]] | None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Normalize common LLM schema aliases cleanly before strict ``geom_schema`` validation."""
    out = dict(scene)
    merged_constraints = [dict(c) for c in (constraints or []) if isinstance(c, dict)]

    # Nodes: normalize common aliases (`line_through` -> `line`, `x_expr`/`y_expr`/`z_expr` on point_expr)
    pt_ids: set[str] = set()
    if isinstance(out.get("nodes"), list):
        norm_nodes = []
        for nd in out["nodes"]:
            if not isinstance(nd, dict):
                norm_nodes.append(nd)
                continue
            nd2 = dict(nd)
            op = nd2.get("op")
            if op == "line_through":
                nd2["op"] = "line"
            elif op in ("point_expr", "point3_expr"):
                for ak, bk in (("x_expr", "x"), ("y_expr", "y"), ("z_expr", "z")):
                    if ak in nd2 and bk not in nd2:
                        nd2[bk] = nd2.pop(ak)
            if str(nd2.get("op") or "").startswith("point") and nd2.get("id"):
                pt_ids.add(str(nd2["id"]))
            norm_nodes.append(nd2)
        out["nodes"] = norm_nodes

    # Readouts: promote `label` -> `label_zh`, rewrite `T_x`/`T.x` -> `pt_T_x` for known point IDs
    if isinstance(out.get("readouts"), list):
        norm_ro = []
        for ro in out["readouts"]:
            if not isinstance(ro, dict):
                norm_ro.append(ro)
                continue
            r = dict(ro)
            if "label_zh" not in r and isinstance(r.get("label"), str):
                r["label_zh"] = r.pop("label")
            elif "label" in r:
                r.pop("label", None)
            if isinstance(r.get("expr"), str) and pt_ids:
                ex = r["expr"]
                for pid in pt_ids:
                    ex = re.sub(rf"\b{re.escape(pid)}[._]([xyz])\b", rf"pt_{pid}_\1", ex)
                r["expr"] = ex
            norm_ro.append(r)
        out["readouts"] = norm_ro

    # Invariants: relocate symbolic `kind`-based entries into `sympy_constraints`, map `id` -> `name`
    if isinstance(out.get("invariants"), list):
        norm_inv = []
        for inv in out["invariants"]:
            if not isinstance(inv, dict):
                norm_inv.append(inv)
                continue
            if "kind" in inv and "expr" not in inv:
                merged_constraints.append(dict(inv))
                continue
            iv = dict(inv)
            if "name" not in iv and isinstance(iv.get("id"), str):
                iv["name"] = iv.pop("id")
            norm_inv.append(iv)
        out["invariants"] = norm_inv

    return out, merged_constraints


def _enrich_2d_svg_interactivity(svg: str, scene: dict[str, Any], sol: SolvedScene) -> str:
    """Annotate 2D compiled SVGs with ``data-elem-*`` points/labels, ``data-aux`` dashed lines & ``data-params-json``."""
    try:
        ET.register_namespace("", "http://www.w3.org/2000/svg")
        root = ET.fromstring(svg)
    except ET.ParseError:
        return svg.replace('stroke-dasharray="5 4"', 'stroke-dasharray="5 4" data-aux="true"')

    tf = sol.transform
    node_specs = {str(n["id"]): n for n in (scene.get("nodes") or []) if isinstance(n, dict) and n.get("id")}
    pt_meta: list[tuple[float, float, str, str, str, str]] = []
    label_lookup: dict[str, tuple[str, str, str, str]] = {}
    for nid, sn in sol.nodes.items():
        if sn.state != "ok" or sn.kind != "point":
            continue
        ns = node_specs.get(nid, {})
        if ns.get("hidden"):
            continue
        px, py = tf.to_pixel(sn.x, sn.y)
        lbl = str(ns.get("label") or nid)
        val = f"({sn.x:.3f}, {sn.y:.3f})".replace(".000", "")
        rel = f"{sn.op} point"
        pt_meta.append((px, py, nid, lbl, val, rel))
        norm_lbl = lbl.replace("_", "").replace("{", "").replace("}", "").strip()
        if norm_lbl and norm_lbl not in label_lookup:
            label_lookup[norm_lbl] = (nid, lbl, val, rel)

    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1].lower() if "}" in str(el.tag) else str(el.tag).lower()
        dash = el.attrib.get("stroke-dasharray")
        if dash and dash != "3 2" and tag in ("line", "path", "polyline", "circle") and "data-aux" not in el.attrib:
            el.set("data-aux", "true")
        if tag == "circle" and "data-elem-id" not in el.attrib:
            try:
                cx, cy, r = float(el.attrib.get("cx", "nan")), float(el.attrib.get("cy", "nan")), float(el.attrib.get("r", "0"))
            except ValueError:
                continue
            if r <= 7.0:
                for px, py, nid, lbl, val, rel in pt_meta:
                    if math.hypot(cx - px, cy - py) <= 1.8:
                        el.set("data-elem-id", f"pt_{nid}")
                        el.set("data-elem-label", lbl)
                        el.set("data-elem-value", val)
                        el.set("data-elem-relation", rel)
                        el.set("data-rel-group", f"pt_{nid}")
                        break
        elif tag == "text" and "data-elem-id" not in el.attrib:
            txt = "".join(el.itertext()).strip()
            hit = label_lookup.get(txt)
            if hit:
                nid, lbl, val, rel = hit
                el.set("data-elem-id", f"pt_{nid}")
                el.set("data-elem-label", lbl)
                el.set("data-elem-value", val)
                el.set("data-elem-relation", rel)
                el.set("data-rel-group", f"pt_{nid}")

    if "data-params-json" not in root.attrib and scene.get("params"):
        tunable = [
            {
                "name": str(p["name"]),
                "label": str(p.get("label_zh") or p["name"]),
                "min": p["min"],
                "max": p["max"],
                "step": p.get("step", 0.1),
                "value": sol.raw_params.get(str(p["name"]), p["initial"]),
                "unit": str(p.get("unit") or ""),
            }
            for p in (scene.get("params") or [])[:3]
            if isinstance(p, dict) and p.get("kind") in ("float", "int") and p.get("min") is not None and p.get("max") is not None
        ]
        if tunable:
            root.set("data-params-json", json.dumps(tunable, ensure_ascii=False, separators=(",", ":")))

    out = ET.tostring(root, encoding="unicode")
    if "ns0:" in out:
        out = out.replace("xmlns:ns0=", "xmlns=").replace("<ns0:", "<").replace("</ns0:", "</")
    return out


def compile_verified_diagram(
    payload: str | dict[str, Any],
    *,
    theme: str = "light",
    lang: str = "zh",
    enhanced_3d: bool = True,
) -> VerifiedDiagramOutput:
    """Compile any ``lucern.geom.v1`` / ``lucern.physics.v1`` / motherboard spec with SymPy + Aesthetic gates."""
    eff_lang = "en" if str(lang or "zh").strip().lower().startswith("en") else "zh"
    if isinstance(payload, dict):
        obj: dict[str, Any] | None = dict(payload)
        parse_err: str | None = None
    else:
        obj, parse_err = _parse_geom_candidate_json(str(payload or ""))

    if parse_err is not None or obj is None:
        return VerifiedDiagramOutput(ok=False, error=parse_err or "Invalid JSON object for geometry payload.")

    if "motherboard_id" in obj and "geom_template_id" not in obj:
        obj["geom_template_id"] = obj["motherboard_id"]
    if obj.get("lang"):
        eff_lang = "en" if str(obj["lang"]).strip().lower().startswith("en") else "zh"

    # Unwrap unified lucern.diagram.v1 wrapper if used
    if obj.get("schema_version") == "lucern.diagram.v1" and isinstance(obj.get("scene"), dict):
        inner = dict(obj["scene"])
        if "sympy_constraints" in obj and "sympy_constraints" not in inner:
            inner["sympy_constraints"] = obj["sympy_constraints"]
        obj = inner

    # Path A: Physics primitive spec or phys_* motherboard ID
    prim, phys_params, phys_claimed, phys_title = _extract_physics_request(obj)
    if prim is not None:
        mb_tag = str(obj.get("geom_template_id") or prim)
        return _compile_physics_verified(
            prim, phys_params, phys_claimed, phys_title,
            theme=theme, eff_lang=eff_lang, mb_id=mb_tag,
        )

    # Path B: Core motherboard or custom lucern.geom.v1 scene
    mb_id: str | None = None
    constraints = obj.get("sympy_constraints") if isinstance(obj.get("sympy_constraints"), list) else None
    camera_override = obj.get("camera") if isinstance(obj.get("camera"), dict) else None
    dihedral_spec = obj.get("dihedral_spec") if isinstance(obj.get("dihedral_spec"), dict) else None

    if "geom_template_id" in obj:
        mb_id = str(obj.get("geom_template_id") or "").strip()
        if mb_id not in LIST_MOTHERBOARD_IDS:
            close = difflib.get_close_matches(mb_id, EXTENDED_MOTHERBOARD_IDS, n=4, cutoff=0.4)
            hint = f" Did you mean: {', '.join(close)}?" if close else ""
            sample = ", ".join(LIST_MOTHERBOARD_IDS[:8])
            return VerifiedDiagramOutput(
                ok=False,
                motherboard_id=mb_id or None,
                error=f"Unknown geom_template_id {mb_id!r}.{hint} Valid IDs ({len(LIST_MOTHERBOARD_IDS)} core + 6 physics) include: {sample}, ...",
            )
        raw_params = obj.get("params")
        if raw_params is not None and not isinstance(raw_params, dict):
            return VerifiedDiagramOutput(
                ok=False,
                motherboard_id=mb_id,
                error=f"Invalid 'params' for {mb_id}: expected JSON object, got {type(raw_params).__name__}.",
            )
        raw_title = obj.get("title")
        title_arg = str(raw_title) if isinstance(raw_title, str) and raw_title.strip() else None
        scene = instantiate_motherboard(
            mb_id,
            params=raw_params,
            lang=eff_lang,
            hide_unknowns=bool(obj.get("hide_unknowns", False)),
            title=title_arg,
            custom_labels=obj.get("custom_labels") if isinstance(obj.get("custom_labels"), dict) else None,
            camera=camera_override,
            bounds=obj.get("bounds") if isinstance(obj.get("bounds"), (list, tuple)) else None,
        )
    else:
        scene = {k: v for k, v in obj.items() if k not in ("sympy_constraints", "dihedral_spec")}
        scene, constraints = _normalize_llm_geom_scene(scene, constraints)

    schema_errs = validate_geom_scene(scene)
    if schema_errs:
        return VerifiedDiagramOutput(
            ok=False,
            motherboard_id=mb_id,
            error="Schema validation failed: " + "; ".join(schema_errs[:5]) + ". Fix the invalid node/schema field.",
        )

    try:
        sol = solve_scene(scene)
    except Exception as exc:
        return VerifiedDiagramOutput(
            ok=False,
            motherboard_id=mb_id,
            error=f"Solver failed: {exc}. Ensure DAG is acyclic and expressions are valid.",
        )

    node_specs = {str(n["id"]): dict(n) for n in (scene.get("nodes") or []) if isinstance(n, dict) and n.get("id")}
    for nid in sol.order:
        sn = sol.nodes.get(nid)
        spec = node_specs.get(nid, {})
        if sn is None or sn.state != "ok":
            if spec.get("on_miss") == "skip" or spec.get("on_parallel") == "skip" or spec.get("on_inside") == "skip":
                continue
            return VerifiedDiagramOutput(ok=False, motherboard_id=mb_id, error=_diagnose_undefined_node(nid, spec, sol))

    # Mandatory SymPy deterministic mathematical gate (< 1e-6) + symbolic auto-repair
    sym_res = verify_and_repair_geom_scene(scene, constraints=constraints)
    if not sym_res.ok:
        return VerifiedDiagramOutput(
            ok=False,
            motherboard_id=mb_id,
            sympy_result=sym_res,
            error=sym_res.format_diagnostic_summary(),
            diagnostics=tuple(sym_res.diagnostics),
        )
    if sym_res.corrected_payload is not None and sym_res.repairs:
        scene = sym_res.corrected_payload
        sol = solve_scene(scene)

    inv_rep = verify_scene_invariants(scene)
    if (
        not inv_rep.ok
        or inv_rep.max_residual >= 1e-6
        or inv_rep.nan_count > 0
        or inv_rep.out_of_bounds > 0
    ):
        err_tail = "; ".join(inv_rep.errors[:4]) if inv_rep.errors else "invariant threshold exceeded"
        return VerifiedDiagramOutput(
            ok=False,
            motherboard_id=mb_id,
            sympy_result=sym_res,
            error=(
                f"Invariant verification failed (max_residual={inv_rep.max_residual:.3e}, "
                f"oob={inv_rep.out_of_bounds}, nan={inv_rep.nan_count}): {err_tail}. "
                f"Adjust viewport bounds or conflicting parameters."
            ),
        )

    try:
        if enhanced_3d and str(scene.get("engine") or "") == "spatial3d" and not any(
            n.get("op") in ("sphere", "cylinder_cone", "unfold_net", "surface_3d", "helix3")
            for n in (scene.get("nodes") or [])
        ):
            raw_svg = render_spatial3d_enhanced_svg(
                scene,
                theme=theme,
                dihedral_spec=dihedral_spec,
            )
        else:
            raw_svg = compile_scene_to_svg(scene, theme=theme)
            if str(scene.get("engine") or "") != "spatial3d":
                raw_svg = _enrich_2d_svg_interactivity(raw_svg, scene, sol)
    except Exception as exc:
        return VerifiedDiagramOutput(ok=False, motherboard_id=mb_id, sympy_result=sym_res, error=f"Static SVG compilation failed: {exc}")

    if not raw_svg.startswith("<svg") or "NaN" in raw_svg or "Infinity" in raw_svg or "var(--" in raw_svg:
        return VerifiedDiagramOutput(ok=False, motherboard_id=mb_id, sympy_result=sym_res, error="Static SVG output failed L1 hygiene (NaN/Infinity/var(--).")

    # Mandatory 2D Visual Aesthetic Linter + Auto-Repair gate
    lint_rep = lint_svg_aesthetics(raw_svg, theme=theme, auto_fix=True)
    if not lint_rep.ok:
        unfixed = [iss.message for iss in lint_rep.issues if not iss.fixed][:3]
        return VerifiedDiagramOutput(
            ok=False,
            motherboard_id=mb_id,
            sympy_result=sym_res,
            aesthetic_report=lint_rep,
            error="Aesthetic linter failed after auto-repair: " + ("; ".join(unfixed) or str(lint_rep.metrics)),
        )

    try:
        html_doc = render_geom_scene_html(scene, lang=eff_lang)
    except Exception as exc:
        return VerifiedDiagramOutput(ok=False, motherboard_id=mb_id, sympy_result=sym_res, aesthetic_report=lint_rep, error=f"HTML host rendering failed: {exc}")

    red_err = _check_red_lines_html(html_doc)
    if red_err:
        return VerifiedDiagramOutput(ok=False, motherboard_id=mb_id, sympy_result=sym_res, aesthetic_report=lint_rep, error=red_err)

    ro_specs = {str(r.get("id")): r for r in (scene.get("readouts") or []) if isinstance(r, dict)}
    clean_readouts: list[dict[str, Any]] = []
    for ro in sol.readouts:
        r_item = dict(ro)
        if r_item.get("state") == "undefined":
            raw_expr = str(ro_specs.get(str(r_item.get("id")), {}).get("expr") or "").strip()
            sn_pt = sol.nodes.get(raw_expr)
            if sn_pt is not None and sn_pt.state == "ok":
                if sn_pt.kind == "point":
                    r_item["state"] = "ok"
                    r_item["text"] = f"({sn_pt.x:.2f}, {sn_pt.y:.2f})"
                elif sn_pt.kind == "point3" and "pos3" in sn_pt.extra:
                    p3 = sn_pt.extra["pos3"]
                    r_item["state"] = "ok"
                    r_item["text"] = f"({p3[0]:.2f}, {p3[1]:.2f}, {p3[2]:.2f})"
        clean_readouts.append(r_item)

    return VerifiedDiagramOutput(
        ok=True,
        svg=lint_rep.svg,
        html=html_doc,
        readouts=tuple(clean_readouts),
        motherboard_id=mb_id,
        sympy_result=sym_res,
        aesthetic_report=lint_rep,
    )


def _compile_and_verify(
    obj: dict[str, Any] | None,
    parse_err: str | None,
    eff_lang: str,
) -> tuple[str | None, str | None, str | None]:
    """Return ``(compiled_html, diagnostic_error, mb_id)``."""
    if parse_err is not None or obj is None:
        return None, (parse_err or "Invalid JSON object for geometry payload."), None
    res = compile_verified_diagram(obj, theme="light", lang=eff_lang, enhanced_3d=True)
    if res.ok and res.html:
        return res.html, None, res.motherboard_id
    return None, res.error or "Geometry compilation failed.", res.motherboard_id


def intercept_geom_v1_payload(
    raw: str,
    *,
    attempt: int = 1,
    lang: str = "zh",
) -> GeomInterceptResult:
    """Intercept and compile ``lucern.geom.v1`` / motherboard JSON payloads inside ``vid == 'html'``."""
    from deeptutor.agents.visualize.utils import VisualizationAuditReport

    obj, parse_err = _parse_geom_candidate_json(raw)
    if obj is None:
        if parse_err is None:
            return GeomInterceptResult(intercepted=False)
        eff_lang = "en" if str(lang or "zh").strip().lower().startswith("en") else "zh"
        if attempt >= 3:
            honest_html = _build_honest_degradation_html(parse_err, lang=eff_lang)
            return GeomInterceptResult(
                intercepted=True,
                honest_degradation=True,
                report=VisualizationAuditReport(
                    ok=True,
                    normalized_payload=honest_html,
                    data=honest_html,
                    auto_repaired=True,
                    soft_warnings=["honest_degradation"],
                    geom_intercepted=True,
                    motherboard_id=None,
                    honest_degradation=True,
                ),
            )
        return GeomInterceptResult(
            intercepted=True,
            report=VisualizationAuditReport(
                ok=False,
                normalized_payload=raw,
                error=parse_err,
                hard_errors=[parse_err],
                geom_intercepted=True,
                motherboard_id=None,
                honest_degradation=False,
            ),
        )

    if not _has_geom_trigger_key(obj):
        return GeomInterceptResult(intercepted=False)

    # Normalize "motherboard_id" alias -> "geom_template_id"
    norm_obj = dict(obj)
    if "motherboard_id" in norm_obj and "geom_template_id" not in norm_obj:
        norm_obj["geom_template_id"] = norm_obj["motherboard_id"]

    eff_lang = "en" if str(norm_obj.get("lang") or lang).strip().lower().startswith("en") else "zh"

    html_doc, diag_err, mb_id = _compile_and_verify(norm_obj, None, eff_lang)
    if html_doc is not None and diag_err is None:
        return GeomInterceptResult(
            intercepted=True,
            motherboard_id=mb_id,
            honest_degradation=False,
            report=VisualizationAuditReport(
                ok=True,
                normalized_payload=html_doc,
                data=html_doc,
                soft_warnings=[],
                geom_intercepted=True,
                motherboard_id=mb_id,
                honest_degradation=False,
            ),
        )

    err_msg = diag_err or "Geometry compilation failed."
    if attempt >= 3:
        honest_html = _build_honest_degradation_html(err_msg, lang=eff_lang, mb_id=mb_id)
        return GeomInterceptResult(
            intercepted=True,
            motherboard_id=mb_id,
            honest_degradation=True,
            report=VisualizationAuditReport(
                ok=True,
                normalized_payload=honest_html,
                data=honest_html,
                auto_repaired=True,
                soft_warnings=["honest_degradation"],
                geom_intercepted=True,
                motherboard_id=mb_id,
                honest_degradation=True,
            ),
        )

    return GeomInterceptResult(
        intercepted=True,
        motherboard_id=mb_id,
        honest_degradation=False,
        report=VisualizationAuditReport(
            ok=False,
            normalized_payload=raw,
            error=err_msg,
            hard_errors=[err_msg],
            geom_intercepted=True,
            motherboard_id=mb_id,
            honest_degradation=False,
        ),
    )


__all__ = [
    "GeomInterceptResult",
    "VerifiedDiagramOutput",
    "compile_verified_diagram",
    "intercept_geom_v1_payload",
    "is_geom_v1_json_candidate",
]
