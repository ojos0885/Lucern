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

from deeptutor.learning.atlas.kit_v2.geom_html_host import render_geom_scene_html
from deeptutor.learning.atlas.kit_v2.geom_motherboards import (
    LIST_MOTHERBOARD_IDS,
    instantiate_motherboard,
)
from deeptutor.learning.atlas.kit_v2.geom_schema import validate_geom_scene
from deeptutor.learning.atlas.kit_v2.geom_solver import (
    SolvedScene,
    solve_scene,
    verify_scene_invariants,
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
    r'"(?:schema_version|geom_template_id|motherboard_id)"'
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
    """Outcome of checking/compiling a ``lucern.geom.v1`` or motherboard JSON payload."""

    intercepted: bool
    report: Any = None
    motherboard_id: str | None = None
    honest_degradation: bool = False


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
    return (
        obj.get("schema_version") == "lucern.geom.v1"
        or "geom_template_id" in obj
        or "motherboard_id" in obj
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


def _compile_and_verify(
    obj: dict[str, Any] | None,
    parse_err: str | None,
    eff_lang: str,
) -> tuple[str | None, str | None, str | None]:
    """Return ``(compiled_html, diagnostic_error, mb_id)``."""
    if parse_err is not None or obj is None:
        return None, (parse_err or "Invalid JSON object for geometry payload."), None

    mb_id: str | None = None
    if "geom_template_id" in obj:
        mb_id = str(obj.get("geom_template_id") or "").strip()
        if mb_id not in LIST_MOTHERBOARD_IDS:
            close = difflib.get_close_matches(mb_id, LIST_MOTHERBOARD_IDS, n=4, cutoff=0.4)
            hint = f" Did you mean: {', '.join(close)}?" if close else ""
            sample = ", ".join(LIST_MOTHERBOARD_IDS[:8])
            return (
                None,
                f"Unknown geom_template_id {mb_id!r}.{hint} Valid IDs ({len(LIST_MOTHERBOARD_IDS)} total) include: {sample}, ...",
                mb_id or None,
            )
        raw_params = obj.get("params")
        if raw_params is not None and not isinstance(raw_params, dict):
            return (
                None,
                f"Invalid 'params' for {mb_id}: expected JSON object, got {type(raw_params).__name__}.",
                mb_id,
            )
        raw_title = obj.get("title")
        title_arg = str(raw_title) if isinstance(raw_title, str) and raw_title.strip() else None
        scene = instantiate_motherboard(
            mb_id,
            params=raw_params,
            lang=eff_lang,
            hide_unknowns=bool(obj.get("hide_unknowns", False)),
            title=title_arg,
        )
    else:
        scene = obj

    schema_errs = validate_geom_scene(scene)
    if schema_errs:
        return (
            None,
            "Schema validation failed: " + "; ".join(schema_errs[:5]) + ". Fix the invalid node/schema field.",
            mb_id,
        )

    try:
        sol = solve_scene(scene)
    except Exception as exc:
        return None, f"Solver failed: {exc}. Ensure DAG is acyclic and expressions are valid.", mb_id

    node_specs = {str(n["id"]): dict(n) for n in (scene.get("nodes") or []) if isinstance(n, dict) and n.get("id")}
    for nid in sol.order:
        sn = sol.nodes.get(nid)
        spec = node_specs.get(nid, {})
        if sn is None or sn.state != "ok":
            if spec.get("on_miss") == "skip" or spec.get("on_parallel") == "skip" or spec.get("on_inside") == "skip":
                continue
            return None, _diagnose_undefined_node(nid, spec, sol), mb_id

    inv_rep = verify_scene_invariants(scene)
    if (
        not inv_rep.ok
        or inv_rep.max_residual >= 1e-6
        or inv_rep.nan_count > 0
        or inv_rep.out_of_bounds > 0
    ):
        err_tail = "; ".join(inv_rep.errors[:4]) if inv_rep.errors else "invariant threshold exceeded"
        return (
            None,
            f"Invariant verification failed (max_residual={inv_rep.max_residual:.3e}, "
            f"oob={inv_rep.out_of_bounds}, nan={inv_rep.nan_count}): {err_tail}. "
            f"Adjust viewport bounds or conflicting parameters.",
            mb_id,
        )

    try:
        svg = compile_scene_to_svg(scene, theme="light")
    except Exception as exc:
        return None, f"Static SVG compilation failed: {exc}", mb_id
    if not svg.startswith("<svg") or "NaN" in svg or "Infinity" in svg or "var(--" in svg:
        return None, "Static SVG output failed L1 hygiene (NaN/Infinity/var(--).", mb_id

    try:
        html_doc = render_geom_scene_html(scene, lang=eff_lang)
    except Exception as exc:
        return None, f"HTML host rendering failed: {exc}", mb_id

    red_err = _check_red_lines_html(html_doc)
    if red_err:
        return None, red_err, mb_id

    return html_doc, None, mb_id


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
    "intercept_geom_v1_payload",
    "is_geom_v1_json_candidate",
]
