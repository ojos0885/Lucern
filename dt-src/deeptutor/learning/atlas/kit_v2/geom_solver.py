"""Pure-stdlib topological DAG constraint solver and invariant verifier for ``lucern.geom.v1``.

Supports:
- Kahn topological sort (cycle rejection)
- All 30 ``Euclid2DNode`` ops + all 12 ``Analytic2DNode`` ops + helper Euclidean ops in ``analytic2d``
- Hungarian 2x2 minimal-displacement continuous branch tracking for ``intersect_cl`` / ``intersect_cc``
- Graceful ``state="undefined"`` on ``Delta < 0`` / degenerate constructions (0 ``NaN`` leaks)
- Canonical world-to-pixel transform matching ``euclid2d.ts`` / ``analytic2d.ts``
- ``verify_scene_invariants(scene, param_grid=None)`` with residual & out-of-bounds checks
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
import math
import re
from typing import Any

from .geom_expr import compile_safe_geom_expr, extract_expr_identifiers
from .label_placer import DEFAULT_PADDING_PX, LabelItem, place_labels

_PT_COORD_RE = re.compile(r"^pt_([A-Za-z_][A-Za-z0-9_]{0,31})_[xy]$")
_SAFE_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,31}$")
_EPS = 1e-12

_REF_KEYS: tuple[str, ...] = (
    "a", "b", "c", "d", "p", "o", "vertex", "center", "through",
    "circle", "c1", "c2", "from", "src", "point", "fn_id", "f_id", "g_id",
)
_EXPR_KEYS: tuple[str, ...] = (
    "ratio_expr", "radius_expr", "deg_expr", "dx_expr", "dy_expr", "scale_expr",
    "expr", "x_expr", "y_expr", "r_expr", "e_expr", "p_expr", "x0_expr",
    "h_expr", "a_expr", "b_expr", "dy_dx_expr", "density_expr",
)


@dataclass(frozen=True, slots=True)
class ViewportTransform:
    """Canonical world <-> pixel transform matching JS runtime 1:1."""

    engine: str
    width: float
    height: float
    pad: float
    bounds: tuple[float, float, float, float]
    scale_x: float
    scale_y: float
    xmid: float
    ymid: float

    def to_pixel(self, wx: float, wy: float) -> tuple[float, float]:
        if self.engine == "euclid2d":
            return (self.width * 0.5 + (wx - self.xmid) * self.scale_x, self.height * 0.5 - (wy - self.ymid) * self.scale_y)
        xmin, xmax, ymin, ymax = self.bounds
        return (self.pad + ((wx - xmin) / (xmax - xmin)) * (self.width - 2.0 * self.pad), self.height - self.pad - ((wy - ymin) / (ymax - ymin)) * (self.height - 2.0 * self.pad))

    def to_world(self, px: float, py: float) -> tuple[float, float]:
        if self.engine == "euclid2d":
            return (self.xmid + (px - self.width * 0.5) / self.scale_x, self.ymid - (py - self.height * 0.5) / self.scale_y)
        xmin, xmax, ymin, ymax = self.bounds
        return (xmin + ((px - self.pad) / max(1e-9, self.width - 2.0 * self.pad)) * (xmax - xmin), ymin + ((self.height - self.pad - py) / max(1e-9, self.height - 2.0 * self.pad)) * (ymax - ymin))


def normalize_analytic2d_bounds(
    bounds: tuple[float, float, float, float] | list[float],
    width: float,
    height: float,
    pad: float,
) -> tuple[float, float, float, float]:
    xmin, xmax, ymin, ymax = (float(v) for v in bounds)
    if xmax <= xmin:
        xmax = xmin + 1.0
    if ymax <= ymin:
        ymax = ymin + 1.0
    inner_w, inner_h = max(1.0, width - 2.0 * pad), max(1.0, height - 2.0 * pad)
    target_aspect = inner_w / inner_h
    xr = xmax - xmin
    yr = ymax - ymin
    cur_aspect = xr / yr
    if abs(cur_aspect - target_aspect) > 1e-6 * target_aspect:
        if cur_aspect < target_aspect:
            half_x = 0.5 * yr * target_aspect
            xmid = 0.5 * (xmin + xmax)
            xmin, xmax = xmid - half_x, xmid + half_x
        else:
            half_y = 0.5 * xr / target_aspect
            ymid = 0.5 * (ymin + ymax)
            ymin, ymax = ymid - half_y, ymid + half_y
    return (round(xmin, 6), round(xmax, 6), round(ymin, 6), round(ymax, 6))


def normalize_analytic2d_scene_viewport(scene: Mapping[str, Any]) -> dict[str, Any]:
    """Return a shallow copy of ``scene`` with equal-aspect ``viewport.bounds`` for ``analytic2d``."""
    out = dict(scene)
    if str(out.get("engine") or "euclid2d") != "analytic2d":
        return out
    vp = dict(out.get("viewport") or {})
    width = float(vp.get("width", 640))
    height = float(vp.get("height", 400))
    pad = float(vp.get("padding_px", DEFAULT_PADDING_PX))
    rb = vp.get("bounds")
    bounds = (
        [float(v) for v in rb]
        if isinstance(rb, (list, tuple)) and len(rb) == 4
        else [-6.0, 6.0, -4.0, 4.0]
    )
    nx0, nx1, ny0, ny1 = normalize_analytic2d_bounds(bounds, width, height, pad)
    vp["bounds"] = [nx0, nx1, ny0, ny1]
    out["viewport"] = vp
    return out


def compute_viewport_transform(scene: Mapping[str, Any]) -> ViewportTransform:
    vp = scene.get("viewport") or {}
    width = float(vp.get("width", 640))
    height = float(vp.get("height", 400))
    pad = float(vp.get("padding_px", DEFAULT_PADDING_PX))
    rb = vp.get("bounds")
    xmin, xmax, ymin, ymax = (float(v) for v in rb) if isinstance(rb, (list, tuple)) and len(rb) == 4 else (-6.0, 6.0, -4.0, 4.0)
    if xmax <= xmin:
        xmax = xmin + 1.0
    if ymax <= ymin:
        ymax = ymin + 1.0
    engine = str(scene.get("engine") or "euclid2d")
    inner_w, inner_h = max(1.0, width - 2.0 * pad), max(1.0, height - 2.0 * pad)
    if engine == "analytic2d":
        xmin, xmax, ymin, ymax = normalize_analytic2d_bounds((xmin, xmax, ymin, ymax), width, height, pad)
        sx = sy = min(inner_w / max(1e-9, xmax - xmin), inner_h / max(1e-9, ymax - ymin))
    elif engine == "euclid2d":
        sx = sy = min(inner_w / (xmax - xmin), inner_h / (ymax - ymin))
    else:
        sx, sy = inner_w / (xmax - xmin), inner_h / (ymax - ymin)
    return ViewportTransform(
        engine=engine, width=width, height=height, pad=pad,
        bounds=(xmin, xmax, ymin, ymax), scale_x=sx, scale_y=sy,
        xmid=0.5 * (xmin + xmax), ymid=0.5 * (ymin + ymax),
    )


@dataclass
class SolvedNode:
    id: str; op: str; state: str = "ok"; kind: str = "unknown"
    x: float = 0.0; y: float = 0.0; x2: float = 0.0; y2: float = 0.0; r: float = 0.0; value: float = 0.0
    pts: list[tuple[float, float]] = field(default_factory=list)
    polylines: list[list[tuple[float, float]]] = field(default_factory=list)
    bars: list[tuple[float, float]] = field(default_factory=list)
    rects: list[tuple[float, float, float, float]] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class SolvedScene:
    scene_id: str; engine: str; raw_params: dict[str, Any]; env: dict[str, float]
    nodes: dict[str, SolvedNode]; order: tuple[str, ...]; transform: ViewportTransform
    readouts: list[dict[str, Any]]; branch_state: dict[str, tuple[tuple[float, float], tuple[float, float]]]


def _toposort_nodes(nodes: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    by_id = {str(n["id"]): n for n in nodes}
    node_ids = set(by_id)
    adj: dict[str, list[str]] = {nid: [] for nid in by_id}
    indeg: dict[str, int] = {nid: 0 for nid in by_id}

    for n in nodes:
        nid = str(n["id"])
        deps: list[str] = []
        seen: set[str] = set()

        def _add(ref: Any) -> None:
            if isinstance(ref, str) and ref in node_ids and ref not in seen:
                seen.add(ref)
                deps.append(ref)

        for k in _REF_KEYS:
            _add(n.get(k))
        for p in n.get("pts") or ():
            _add(p)
        exprs: list[str] = []
        if n.get("op") == "point_expr":
            exprs.extend(n[c] for c in ("x", "y") if isinstance(n.get(c), str))
        exprs.extend(n[k] for k in _EXPR_KEYS if isinstance(n.get(k), str))
        exprs.extend(p for p in (n.get("ps_exprs") or ()) if isinstance(p, str))
        exprs.extend(p for p in (n.get("curve_init") or ()) if isinstance(p, str))
        for ex in exprs:
            for ident in extract_expr_identifiers(ex):
                m = _PT_COORD_RE.match(ident)
                _add(m.group(1) if m else ident)
        for dep in deps:
            if dep == nid:
                raise ValueError(f"Cycle detected involving node {nid!r}")
            adj[dep].append(nid)
            indeg[nid] += 1

    q: deque[str] = deque(str(n["id"]) for n in nodes if indeg[str(n["id"])] == 0)
    ordered: list[Mapping[str, Any]] = []
    while q:
        cur = q.popleft()
        ordered.append(by_id[cur])
        for nxt in adj[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                q.append(nxt)
    if len(ordered) != len(nodes):
        raise ValueError("Cycle detected in scene node dependency graph")
    return ordered


def _build_initial_envs(scene: Mapping[str, Any], overrides: Mapping[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, float]]:
    raw_params: dict[str, Any] = {}
    env: dict[str, float] = {}
    ov = dict(overrides or {})
    for p in scene.get("params") or []:
        name, kind = str(p["name"]), str(p["kind"])
        val = ov.get(name, p["initial"])
        if kind == "bool":
            bval = val if isinstance(val, bool) else str(val).strip().lower() in ("1", "true", "yes")
            raw_params[name] = bval
            env[name] = 1.0 if bval else 0.0
        elif kind in ("int", "float"):
            try:
                fv = float(val) if not isinstance(val, bool) else float(p["initial"])
            except (TypeError, ValueError):
                fv = float(p["initial"])
            if not math.isfinite(fv):
                fv = float(p["initial"])
            if p.get("min") is not None: fv = max(float(p["min"]), fv)
            if p.get("max") is not None: fv = min(float(p["max"]), fv)
            if kind == "int":
                iv = int(round(fv)); raw_params[name], env[name] = iv, float(iv)
            else:
                raw_params[name], env[name] = fv, fv
        elif kind == "enum":
            opts = [str(o["value"]) for o in (p.get("options") or []) if isinstance(o, Mapping) and "value" in o]
            sval = str(val) if val is not None else str(p["initial"])
            if opts and sval not in opts:
                sval = str(p["initial"])
            raw_params[name] = sval
            for idx, opt_v in enumerate(opts):
                if opt_v == sval:
                    env[f"{name}__idx"] = float(idx)
                if _SAFE_IDENT_RE.fullmatch(opt_v):
                    env[f"{name}__{opt_v}"] = 1.0 if opt_v == sval else 0.0
    return raw_params, env


def _hungarian_2x2(p0: tuple[float, float], p1: tuple[float, float], prev0: tuple[float, float], prev1: tuple[float, float]) -> tuple[tuple[float, float], tuple[float, float]]:
    d_keep = (p0[0] - prev0[0]) ** 2 + (p0[1] - prev0[1]) ** 2 + (p1[0] - prev1[0]) ** 2 + (p1[1] - prev1[1]) ** 2
    d_swap = (p0[0] - prev1[0]) ** 2 + (p0[1] - prev1[1]) ** 2 + (p1[0] - prev0[0]) ** 2 + (p1[1] - prev0[1]) ** 2
    return (p0, p1) if d_keep <= d_swap else (p1, p0)


def _eval_compiled(expr_str: str, env: Mapping[str, float]) -> float:
    return compile_safe_geom_expr(expr_str)(env)


def _solve_fn_explicit(expr_str: str, var_name: str, env: Mapping[str, float], bounds: tuple[float, float, float, float], domain: Sequence[float] | None, detect_asym: bool) -> list[list[tuple[float, float]]]:
    xmin, xmax, ymin, ymax = bounds
    dmin = max(xmin, float(domain[0])) if domain and len(domain) == 2 else xmin
    dmax = min(xmax, float(domain[1])) if domain and len(domain) == 2 else xmax
    if dmax <= dmin:
        return []
    fn = compile_safe_geom_expr(expr_str)
    le = dict(env)
    yspan = max(1e-6, ymax - ymin)
    n_steps = 240
    dx = (dmax - dmin) / n_steps
    polylines: list[list[tuple[float, float]]] = []
    cur: list[tuple[float, float]] = []
    prev_y: float | None = None
    for i in range(n_steps + 1):
        xv = dmin + i * dx; le[var_name] = xv; yv = fn(le)
        if not math.isfinite(yv) or abs(yv) > 1e6:
            if len(cur) >= 2: polylines.append(cur)
            cur, prev_y = [], None; continue
        if detect_asym and prev_y is not None and abs(yv - prev_y) > 4.0 * yspan and yv * prev_y < 0.0:
            if len(cur) >= 2: polylines.append(cur)
            cur = []
        cur.append((xv, yv)); prev_y = yv
    if len(cur) >= 2: polylines.append(cur)
    return polylines


def _solve_fn_implicit(expr_str: str, env: Mapping[str, float], bounds: tuple[float, float, float, float], grid_n: int = 64) -> list[list[tuple[float, float]]]:
    xmin, xmax, ymin, ymax = bounds
    n = max(16, min(128, int(grid_n)))
    fn = compile_safe_geom_expr(expr_str)
    le = dict(env)
    dx, dy = (xmax - xmin) / n, (ymax - ymin) / n
    vals: list[list[float]] = []
    for iy in range(n + 1):
        le["y"] = ymin + iy * dy
        row: list[float] = []
        for ix in range(n + 1):
            le["x"] = xmin + ix * dx
            row.append(fn(le))
        vals.append(row)

    def _interp(x1: float, y1: float, v1: float, x2: float, y2: float, v2: float) -> tuple[float, float]:
        dv = v2 - v1
        t = 0.5 if abs(dv) < 1e-12 else max(0.0, min(1.0, -v1 / dv))
        return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))

    table = {
        1: ((3, 0),), 2: ((0, 1),), 3: ((3, 1),), 4: ((1, 2),), 6: ((0, 2),), 7: ((3, 2),),
        8: ((2, 3),), 9: ((0, 2),), 11: ((1, 2),), 12: ((3, 1),), 13: ((0, 1),), 14: ((3, 0),),
    }
    segs: list[list[tuple[float, float]]] = []
    for iy in range(n):
        y0, y1 = ymin + iy * dy, ymin + (iy + 1) * dy
        for ix in range(n):
            x0, x1 = xmin + ix * dx, xmin + (ix + 1) * dx
            v0, v1, v2, v3 = vals[iy][ix], vals[iy][ix + 1], vals[iy + 1][ix + 1], vals[iy + 1][ix]
            if not (math.isfinite(v0) and math.isfinite(v1) and math.isfinite(v2) and math.isfinite(v3)): continue
            code = (1 if v0 > 0 else 0) | (2 if v1 > 0 else 0) | (4 if v2 > 0 else 0) | (8 if v3 > 0 else 0)
            if code in (0, 15): continue
            edges = (_interp(x0, y0, v0, x1, y0, v1), _interp(x1, y0, v1, x1, y1, v2), _interp(x1, y1, v2, x0, y1, v3), _interp(x0, y1, v3, x0, y0, v0))
            if code in (5, 10):
                le["x"], le["y"] = 0.5 * (x0 + x1), 0.5 * (y0 + y1); vc = fn(le)
                pairs = ((3, 0), (1, 2)) if (code == 5) == (math.isfinite(vc) and vc > 0) else ((0, 1), (2, 3))
            else:
                pairs = table.get(code, ())
            for ea, eb in pairs: segs.append([edges[ea], edges[eb]])
    return segs


def _solve_conic(e_val: float, p_val: float, focus: tuple[float, float], orientation: str, bounds: tuple[float, float, float, float]) -> tuple[list[list[tuple[float, float]]], tuple[float, float, float, float], list[list[tuple[float, float]]]]:
    if not (math.isfinite(e_val) and math.isfinite(p_val)) or e_val < 0.0 or p_val <= 1e-9:
        return [], (0.0, 0.0, 0.0, 0.0), []
    fx, fy = focus
    xmin, xmax, ymin, ymax = bounds
    max_r = max(xmax - xmin, ymax - ymin) * 3.0
    if orientation == "left":
        dir_seg, sc, ss = (fx + p_val, ymin, fx + p_val, ymax), 1.0, 0.0
    elif orientation == "up":
        dir_seg, sc, ss = (xmin, fy - p_val, xmax, fy - p_val), 0.0, -1.0
    elif orientation == "down":
        dir_seg, sc, ss = (xmin, fy + p_val, xmax, fy + p_val), 0.0, 1.0
    else:
        dir_seg, sc, ss = (fx - p_val, ymin, fx - p_val, ymax), -1.0, 0.0

    polylines: list[list[tuple[float, float]]] = []
    cur: list[tuple[float, float]] = []
    for i in range(361):
        th = (2.0 * math.pi * i) / 360.0
        ct, st = math.cos(th), math.sin(th)
        denom = 1.0 + e_val * (sc * ct + ss * st)
        r = (e_val * p_val) / denom if denom > 1e-4 else math.nan
        if not math.isfinite(r) or r <= 0.0 or r > max_r:
            if len(cur) >= 2: polylines.append(cur)
            cur = []
        else:
            cur.append((fx + r * ct, fy + r * st))
    if len(cur) >= 2: polylines.append(cur)

    asym_lines: list[list[tuple[float, float]]] = []
    if e_val > 1.0 + 1e-6:
        e2 = e_val * e_val
        c_off, slope = (e2 * p_val) / (e2 - 1.0), math.sqrt(e2 - 1.0)
        if orientation in ("right", "left"):
            cx, cy = fx - sc * c_off, fy
            dx_s = max(abs(xmin - cx), abs(xmax - cx)) + 1.0
            asym_lines = [[(cx - dx_s, cy - slope * dx_s), (cx + dx_s, cy + slope * dx_s)], [(cx - dx_s, cy + slope * dx_s), (cx + dx_s, cy - slope * dx_s)]]
        else:
            cx, cy = fx, fy - ss * c_off
            dy_s = max(abs(ymin - cy), abs(ymax - cy)) + 1.0
            inv_s = 1.0 / slope
            asym_lines = [[(cx - inv_s * dy_s, cy - dy_s), (cx + inv_s * dy_s, cy + dy_s)], [(cx + inv_s * dy_s, cy - dy_s), (cx - inv_s * dy_s, cy + dy_s)]]
    return polylines, dir_seg, asym_lines


def _solve_euclid_op(
    nid: str,
    op: str,
    node: Mapping[str, Any],
    env: dict[str, float],
    solved: dict[str, SolvedNode],
    branch_state: dict[str, tuple[tuple[float, float], tuple[float, float]]],
) -> SolvedNode | None:
    def _pt(ref: str) -> SolvedNode | None:
        sn = solved.get(ref)
        return sn if (sn is not None and sn.state == "ok" and math.isfinite(sn.x) and math.isfinite(sn.y)) else None

    def _undef(kind: str = "point", val: float = 0.0) -> SolvedNode:
        return SolvedNode(id=nid, op=op, state="undefined", kind=kind, value=val)

    if op == "point_free":
        return SolvedNode(id=nid, op=op, kind="point", x=float(node["x"]), y=float(node["y"]))
    if op == "point_expr":
        x, y = _eval_compiled(str(node["x"]), env), _eval_compiled(str(node["y"]), env)
        return SolvedNode(id=nid, op=op, kind="point", x=x, y=y) if (math.isfinite(x) and math.isfinite(y)) else _undef()
    if op in ("point_on_line", "point_on_segment"):
        pa, pb = _pt(str(node["a"])), _pt(str(node["b"]))
        t = float(env.get(str(node["t_param"]), math.nan))
        if pa is None or pb is None or not math.isfinite(t):
            return _undef()
        if op == "point_on_segment":
            t = max(0.0, min(1.0, t))
        return SolvedNode(id=nid, op=op, kind="point", x=pa.x + t * (pb.x - pa.x), y=pa.y + t * (pb.y - pa.y))
    if op == "point_on_circle":
        circ = solved.get(str(node["circle"]))
        if circ is None or circ.state != "ok":
            return _undef()
        rad = float(env.get(str(node["angle_deg_param"]), math.nan)) * math.pi / 180.0 if node.get("angle_deg_param") else float(env.get(str(node["angle_param"]), math.nan))
        if not math.isfinite(rad):
            return _undef()
        return SolvedNode(id=nid, op=op, kind="point", x=circ.x + circ.r * math.cos(rad), y=circ.y + circ.r * math.sin(rad))
    if op == "point_ratio":
        pa, pb, r = _pt(str(node["a"])), _pt(str(node["b"])), _eval_compiled(str(node["ratio_expr"]), env)
        return SolvedNode(id=nid, op=op, kind="point", x=pa.x + r * (pb.x - pa.x), y=pa.y + r * (pb.y - pa.y)) if (pa and pb and math.isfinite(r)) else _undef()
    if op == "midpoint":
        pa, pb = _pt(str(node["a"])), _pt(str(node["b"]))
        return SolvedNode(id=nid, op=op, kind="point", x=0.5 * (pa.x + pb.x), y=0.5 * (pa.y + pb.y)) if (pa and pb) else _undef()
    if op == "foot_perp":
        pp, pa, pb = _pt(str(node["p"])), _pt(str(node["a"])), _pt(str(node["b"]))
        if pp is None or pa is None or pb is None:
            return _undef()
        dx, dy = pb.x - pa.x, pb.y - pa.y
        l2 = dx * dx + dy * dy
        if l2 < _EPS * _EPS:
            return _undef()
        t = ((pp.x - pa.x) * dx + (pp.y - pa.y) * dy) / l2
        return SolvedNode(id=nid, op=op, kind="point", x=pa.x + t * dx, y=pa.y + t * dy)
    if op in ("circumcenter", "incenter", "centroid", "orthocenter"):
        pa, pb, pc = _pt(str(node["a"])), _pt(str(node["b"])), _pt(str(node["c"]))
        if pa is None or pb is None or pc is None:
            return _undef()
        if op == "centroid":
            return SolvedNode(id=nid, op=op, kind="point", x=(pa.x + pb.x + pc.x) / 3.0, y=(pa.y + pb.y + pc.y) / 3.0)
        area2 = (pb.x - pa.x) * (pc.y - pa.y) - (pb.y - pa.y) * (pc.x - pa.x)
        if abs(area2) < _EPS:
            return _undef()
        if op == "incenter":
            la, lb, lc = math.hypot(pb.x - pc.x, pb.y - pc.y), math.hypot(pc.x - pa.x, pc.y - pa.y), math.hypot(pa.x - pb.x, pa.y - pb.y)
            per = la + lb + lc
            return _undef() if per < _EPS else SolvedNode(id=nid, op=op, kind="point", x=(la * pa.x + lb * pb.x + lc * pc.x) / per, y=(la * pa.y + lb * pb.y + lc * pc.y) / per)
        d = 2.0 * area2
        a2, b2, c2 = pa.x * pa.x + pa.y * pa.y, pb.x * pb.x + pb.y * pb.y, pc.x * pc.x + pc.y * pc.y
        ux = (a2 * (pb.y - pc.y) + b2 * (pc.y - pa.y) + c2 * (pa.y - pb.y)) / d
        uy = (a2 * (pc.x - pb.x) + b2 * (pa.x - pc.x) + c2 * (pb.x - pa.x)) / d
        if op == "circumcenter":
            return SolvedNode(id=nid, op=op, kind="point", x=ux, y=uy)
        return SolvedNode(id=nid, op=op, kind="point", x=pa.x + pb.x + pc.x - 2.0 * ux, y=pa.y + pb.y + pc.y - 2.0 * uy)
    if op == "intersect_ll":
        pa, pb, pc, pd = _pt(str(node["a"])), _pt(str(node["b"])), _pt(str(node["c"])), _pt(str(node["d"]))
        if not (pa and pb and pc and pd):
            return _undef()
        a1, b1 = pb.y - pa.y, pa.x - pb.x
        a2, b2 = pd.y - pc.y, pc.x - pd.x
        det = a1 * b2 - a2 * b1
        if abs(det) < _EPS:
            return _undef()
        c1, c2 = a1 * pa.x + b1 * pa.y, a2 * pc.x + b2 * pc.y
        return SolvedNode(id=nid, op=op, kind="point", x=(c1 * b2 - c2 * b1) / det, y=(a1 * c2 - a2 * c1) / det)
    if op == "intersect_cl":
        circ, pa, pb = solved.get(str(node["circle"])), _pt(str(node["a"])), _pt(str(node["b"]))
        if circ is None or circ.state != "ok" or pa is None or pb is None:
            return _undef()
        dx, dy = pb.x - pa.x, pb.y - pa.y
        aq = dx * dx + dy * dy
        if aq < _EPS * _EPS:
            return _undef()
        fx, fy = pa.x - circ.x, pa.y - circ.y
        bq, cq = fx * dx + fy * dy, fx * fx + fy * fy - circ.r * circ.r
        disc = bq * bq - aq * cq
        if disc < -_EPS:
            return _undef()
        sq = math.sqrt(max(0.0, disc))
        p0, p1 = (pa.x + ((-bq - sq) / aq) * dx, pa.y + ((-bq - sq) / aq) * dy), (pa.x + ((-bq + sq) / aq) * dx, pa.y + ((-bq + sq) / aq) * dy)
        p_near, p_far = (p1, p0) if math.hypot(p1[0] - pa.x, p1[1] - pa.y) < math.hypot(p0[0] - pa.x, p0[1] - pa.y) else (p0, p1)
        lock, init_b = node.get("branch_lock", 0), node.get("init_branch", 0)
        if lock == "continuous":
            prev = branch_state.get(nid)
            pair = _hungarian_2x2(p_near, p_far, prev[0], prev[1]) if prev else ((p_far, p_near) if init_b in ("far", 1) else (p_near, p_far))
            branch_state[nid] = pair
            return SolvedNode(id=nid, op=op, kind="point", x=pair[0][0], y=pair[0][1])
        pick = p_far if lock in ("far", 1) else p_near
        return SolvedNode(id=nid, op=op, kind="point", x=pick[0], y=pick[1])
    if op == "intersect_cc":
        c1, c2 = solved.get(str(node["c1"])), solved.get(str(node["c2"]))
        if not (c1 and c2 and c1.state == "ok" and c2.state == "ok"):
            return _undef()
        dx, dy = c2.x - c1.x, c2.y - c1.y
        d = math.hypot(dx, dy)
        if d < _EPS or d > c1.r + c2.r + _EPS or d < abs(c1.r - c2.r) - _EPS:
            return _undef()
        ad = (c1.r * c1.r - c2.r * c2.r + d * d) / (2.0 * d)
        h2 = c1.r * c1.r - ad * ad
        if h2 < -_EPS:
            return _undef()
        h = math.sqrt(max(0.0, h2))
        xm, ym, rx, ry = c1.x + ad * dx / d, c1.y + ad * dy / d, -dy * (h / d), dx * (h / d)
        p0, p1 = (xm + rx, ym + ry), (xm - rx, ym - ry)
        lock, init_b = node.get("branch_lock", 0), node.get("init_branch", 0)
        if lock == "continuous":
            prev = branch_state.get(nid)
            pair = _hungarian_2x2(p0, p1, prev[0], prev[1]) if prev else ((p1, p0) if init_b == 1 else (p0, p1))
            branch_state[nid] = pair
            return SolvedNode(id=nid, op=op, kind="point", x=pair[0][0], y=pair[0][1])
        pick = p1 if lock == 1 else p0
        return SolvedNode(id=nid, op=op, kind="point", x=pick[0], y=pick[1])
    if op == "tangent_points":
        circ, pf = solved.get(str(node["circle"])), _pt(str(node["from"]))
        if circ is None or circ.state != "ok" or pf is None:
            return _undef()
        vx, vy = pf.x - circ.x, pf.y - circ.y
        d = math.hypot(vx, vy)
        if d < max(_EPS, circ.r - _EPS):
            return _undef()
        ca = min(1.0, circ.r / d)
        sa = math.sqrt(max(0.0, 1.0 - ca * ca))
        ux, uy = vx / d, vy / d
        wx, wy = -uy, ux
        ta = (circ.x + circ.r * (ca * ux + sa * wx), circ.y + circ.r * (ca * uy + sa * wy))
        tb = (circ.x + circ.r * (ca * ux - sa * wx), circ.y + circ.r * (ca * uy - sa * wy))
        br = node.get("branch", 0)
        if br == "upper":
            pick = ta if (ta[1] > tb[1] or (ta[1] == tb[1] and ta[0] >= tb[0])) else tb
        elif br == "lower":
            pick = ta if (ta[1] < tb[1] or (ta[1] == tb[1] and ta[0] <= tb[0])) else tb
        else:
            pick = tb if br == 1 else ta
        return SolvedNode(id=nid, op=op, kind="point", x=pick[0], y=pick[1])
    if op == "transform_pt":
        src = _pt(str(node["src"]))
        if src is None:
            return _undef()
        kind = str(node["kind"])
        if kind == "translate":
            dx, dy = _eval_compiled(str(node.get("dx_expr", "0")), env), _eval_compiled(str(node.get("dy_expr", "0")), env)
            return SolvedNode(id=nid, op=op, kind="point", x=src.x + dx, y=src.y + dy) if (math.isfinite(dx) and math.isfinite(dy)) else _undef()
        if kind == "rotate":
            ctr = _pt(str(node["center"])) if node.get("center") else SolvedNode(id="_o", op="point_free")
            deg = _eval_compiled(str(node["deg_expr"]), env) if node.get("deg_expr") else float(node.get("deg", 0.0))
            if ctr is None or not math.isfinite(deg):
                return _undef()
            rad = deg * math.pi / 180.0
            c, s, vx, vy = math.cos(rad), math.sin(rad), src.x - ctr.x, src.y - ctr.y
            return SolvedNode(id=nid, op=op, kind="point", x=ctr.x + vx * c - vy * s, y=ctr.y + vx * s + vy * c)
        if kind == "reflect_point":
            ctr = _pt(str(node["center"]))
            return SolvedNode(id=nid, op=op, kind="point", x=2.0 * ctr.x - src.x, y=2.0 * ctr.y - src.y) if ctr else _undef()
        if kind == "reflect_line":
            pa, pb = _pt(str(node["a"])), _pt(str(node["b"]))
            if pa is None or pb is None:
                return _undef()
            dx, dy = pb.x - pa.x, pb.y - pa.y
            l2 = dx * dx + dy * dy
            if l2 < _EPS * _EPS:
                return _undef()
            t = ((src.x - pa.x) * dx + (src.y - pa.y) * dy) / l2
            return SolvedNode(id=nid, op=op, kind="point", x=2.0 * (pa.x + t * dx) - src.x, y=2.0 * (pa.y + t * dy) - src.y)
        if kind == "homothety":
            ctr = _pt(str(node["center"]))
            sc = _eval_compiled(str(node.get("scale_expr", "1")), env)
            return SolvedNode(id=nid, op=op, kind="point", x=ctr.x + sc * (src.x - ctr.x), y=ctr.y + sc * (src.y - ctr.y)) if (ctr and math.isfinite(sc)) else _undef()
        return _undef()
    if op in ("segment", "ray", "line"):
        pa, pb = _pt(str(node["a"])), _pt(str(node["b"]))
        if pa is None or pb is None or (op in ("ray", "line") and math.hypot(pb.x - pa.x, pb.y - pa.y) < _EPS):
            return _undef(op)
        return SolvedNode(id=nid, op=op, kind=op, x=pa.x, y=pa.y, x2=pb.x, y2=pb.y)
    if op == "circle":
        ctr = _pt(str(node["center"]))
        if ctr is None:
            return _undef("circle")
        if node.get("through"):
            pt_t = _pt(str(node["through"]))
            r = math.hypot(pt_t.x - ctr.x, pt_t.y - ctr.y) if pt_t else math.nan
        else:
            r = _eval_compiled(str(node["radius_expr"]), env)
        return SolvedNode(id=nid, op=op, kind="circle", x=ctr.x, y=ctr.y, r=r) if (math.isfinite(r) and r > 0.0) else _undef("circle")
    if op in ("arc", "sector"):
        ctr, pa, pb = _pt(str(node["center"])), _pt(str(node["a"])), _pt(str(node["b"]))
        if ctr is None or pa is None or pb is None:
            return _undef(op)
        r = math.hypot(pa.x - ctr.x, pa.y - ctr.y)
        return _undef(op) if r < _EPS else SolvedNode(id=nid, op=op, kind=op, x=ctr.x, y=ctr.y, r=r, pts=[(pa.x, pa.y), (pb.x, pb.y)], extra={"ccw": bool(node.get("ccw", True))})
    if op == "polygon":
        pts_out: list[tuple[float, float]] = []
        for pid in node.get("pts") or []:
            pt_n = _pt(str(pid))
            if pt_n is None:
                return _undef("polygon")
            pts_out.append((pt_n.x, pt_n.y))
        return SolvedNode(id=nid, op=op, kind="polygon", pts=pts_out)
    if op == "measure_dist":
        pa, pb = _pt(str(node["a"])), _pt(str(node["b"]))
        return SolvedNode(id=nid, op=op, kind="measure", value=math.hypot(pb.x - pa.x, pb.y - pa.y)) if (pa and pb) else _undef("measure", math.nan)
    if op == "measure_dot":
        po, pa, pb = _pt(str(node["o"])), _pt(str(node["a"])), _pt(str(node["b"]))
        return SolvedNode(id=nid, op=op, kind="measure", value=(pa.x - po.x) * (pb.x - po.x) + (pa.y - po.y) * (pb.y - po.y)) if (po and pa and pb) else _undef("measure", math.nan)
    if op == "measure_angle_deg":
        pa, pv, pc = _pt(str(node["a"])), _pt(str(node["vertex"])), _pt(str(node["c"]))
        if not (pa and pv and pc):
            return _undef("measure", math.nan)
        u1x, u1y, u2x, u2y = pa.x - pv.x, pa.y - pv.y, pc.x - pv.x, pc.y - pv.y
        n1, n2 = math.hypot(u1x, u1y), math.hypot(u2x, u2y)
        if n1 < _EPS or n2 < _EPS:
            return _undef("measure", math.nan)
        return SolvedNode(id=nid, op=op, kind="measure", value=math.degrees(math.acos(max(-1.0, min(1.0, (u1x * u2x + u1y * u2y) / (n1 * n2))))))
    if op == "measure_line_angle_deg":
        pa, pb, pc, pd = _pt(str(node["a"])), _pt(str(node["b"])), _pt(str(node["c"])), _pt(str(node["d"]))
        if not (pa and pb and pc and pd):
            return _undef("measure", math.nan)
        u1x, u1y, u2x, u2y = pb.x - pa.x, pb.y - pa.y, pd.x - pc.x, pd.y - pc.y
        n1, n2 = math.hypot(u1x, u1y), math.hypot(u2x, u2y)
        if n1 < _EPS or n2 < _EPS:
            return _undef("measure", math.nan)
        return SolvedNode(id=nid, op=op, kind="measure", value=math.degrees(math.acos(max(0.0, min(1.0, abs(u1x * u2x + u1y * u2y) / (n1 * n2))))))
    return None


def _solve_analytic_op(
    nid: str,
    op: str,
    node: Mapping[str, Any],
    env: dict[str, float],
    raw_params: Mapping[str, Any],
    solved: dict[str, SolvedNode],
    bounds: tuple[float, float, float, float],
) -> SolvedNode:
    def _undef() -> SolvedNode:
        return SolvedNode(id=nid, op=op, state="undefined", kind="analytic", value=math.nan)

    if op == "fn_explicit":
        vname = str(node.get("var") or "x")
        polys = _solve_fn_explicit(str(node["expr"]), vname, env, bounds, node.get("domain"), bool(node.get("detect_asymptotes", True)))
        return SolvedNode(id=nid, op=op, kind="analytic", polylines=polys, extra={"expr": str(node["expr"]), "var": vname, "domain": node.get("domain")})
    if op == "fn_implicit":
        return SolvedNode(id=nid, op=op, kind="analytic", polylines=_solve_fn_implicit(str(node["expr"]), env, bounds, int(node.get("grid") or 64)))
    if op in ("fn_parametric", "fn_polar"):
        rng = node["t_range"] if op == "fn_parametric" else node["theta_range"]
        t0, t1, ns = float(rng[0]), float(rng[1]), max(16, min(480, int(node.get("samples") or 160)))
        le, polys, cur = dict(env), [], []
        if op == "fn_parametric":
            fx, fy = compile_safe_geom_expr(str(node["x_expr"])), compile_safe_geom_expr(str(node["y_expr"]))
            fn_pair = lambda tv: (fx({**le, "t": tv}), fy({**le, "t": tv}))
        else:
            rf = compile_safe_geom_expr(str(node["r_expr"]))
            def fn_pair(th: float) -> tuple[float, float]:
                rv = rf({**le, "theta": th})
                return (rv * math.cos(th), rv * math.sin(th))
        for i in range(ns + 1):
            xv, yv = fn_pair(t0 + (t1 - t0) * (i / ns))
            if math.isfinite(xv) and math.isfinite(yv):
                cur.append((xv, yv))
            else:
                if len(cur) >= 2:
                    polys.append(cur)
                cur = []
        if len(cur) >= 2:
            polys.append(cur)
        return SolvedNode(id=nid, op=op, kind="analytic", polylines=polys)
    if op == "conic_focus_directrix":
        ev, pv = _eval_compiled(str(node["e_expr"]), env), _eval_compiled(str(node["p_expr"]), env)
        foc = node.get("focus") or [0.0, 0.0]
        focus = (float(foc[0]), float(foc[1]))
        ori_raw = str(node.get("orientation_param") or node.get("orientation") or "right")
        ori = str(raw_params.get(ori_raw, ori_raw))
        if ori not in ("right", "left", "up", "down"):
            ori = "right"
        polys, dseg, asyms = _solve_conic(ev, pv, focus, ori, bounds)
        if not polys:
            return _undef()
        return SolvedNode(id=nid, op=op, kind="analytic", polylines=polys, extra={"directrix": dseg, "asymptotes": asyms if node.get("show_asymptotes") else [], "focus": focus, "orientation": ori, "e": ev, "p": pv})
    if op == "tangent_secant":
        fn_node = solved.get(str(node["fn_id"]))
        if fn_node is None or fn_node.state != "ok" or "expr" not in fn_node.extra:
            return _undef()
        f, vname, x0 = compile_safe_geom_expr(str(fn_node.extra["expr"])), str(fn_node.extra.get("var", "x")), _eval_compiled(str(node["x0_expr"]), env)
        if not math.isfinite(x0):
            return _undef()
        le = {**env, vname: x0}
        y0 = f(le)
        if not math.isfinite(y0):
            return _undef()
        if node.get("h_expr"):
            hv = _eval_compiled(str(node["h_expr"]), env)
            if not math.isfinite(hv) or abs(hv) < 1e-9:
                return _undef()
            slope = (f({**env, vname: x0 + hv}) - y0) / hv
        else:
            eps = 1e-5
            slope = (f({**env, vname: x0 + eps}) - f({**env, vname: x0 - eps})) / (2.0 * eps)
        if not math.isfinite(slope):
            return _undef()
        xmin, xmax, _, _ = bounds
        return SolvedNode(id=nid, op=op, kind="analytic", x=x0, y=y0, value=slope, polylines=[[(xmin, y0 + slope * (xmin - x0)), (xmax, y0 + slope * (xmax - x0))]])
    if op == "taylor_poly":
        fn_node = solved.get(str(node["fn_id"]))
        if fn_node is None or fn_node.state != "ok" or "expr" not in fn_node.extra:
            return _undef()
        f, vname, x0 = compile_safe_geom_expr(str(fn_node.extra["expr"])), str(fn_node.extra.get("var", "x")), _eval_compiled(str(node["x0_expr"]), env)
        order = max(0, min(8, int(round(float(env.get(str(node["order_param"]), 1))))))
        if not math.isfinite(x0):
            return _undef()
        le, h, coeffs, fact = dict(env), 0.02, [], 1.0
        for k in range(order + 1):
            if k > 0:
                fact *= k
            acc, sign, binom = 0.0, 1.0, 1.0
            for j in range(k + 1):
                if j > 0:
                    binom = binom * (k - j + 1) / j
                le[vname] = x0 + (k * 0.5 - j) * h
                fv = f(le)
                if not math.isfinite(fv):
                    acc = math.nan
                    break
                acc += sign * binom * fv
                sign = -sign
            deriv = acc / (h ** k) if math.isfinite(acc) else math.nan
            coeffs.append(deriv / fact if math.isfinite(deriv) else 0.0)
        xmin, xmax, _, _ = bounds
        pts = [(xmin + (xmax - xmin) * (i / 160.0), sum(c * ((xmin + (xmax - xmin) * (i / 160.0) - x0) ** k) for k, c in enumerate(coeffs))) for i in range(161)]
        pts = [(x, y) for x, y in pts if math.isfinite(y) and abs(y) < 1e6]
        return SolvedNode(id=nid, op=op, kind="analytic", polylines=[pts] if len(pts) >= 2 else [])
    if op in ("riemann_sum", "area_between"):
        fid = str(node.get("fn_id") or node.get("f_id"))
        fn_node = solved.get(fid)
        if fn_node is None or fn_node.state != "ok" or "expr" not in fn_node.extra:
            return _undef()
        f, vname = compile_safe_geom_expr(str(fn_node.extra["expr"])), str(fn_node.extra.get("var", "x"))
        av, bv = _eval_compiled(str(node["a_expr"]), env), _eval_compiled(str(node["b_expr"]), env)
        if not (math.isfinite(av) and math.isfinite(bv)):
            return _undef()
        le = dict(env)
        if op == "riemann_sum":
            nr = max(1, min(128, int(round(float(env.get(str(node["n_param"]), 6))))))
            rule, dx, rects, total = str(node.get("rule", "mid")), (bv - av) / nr, [], 0.0
            for i in range(nr):
                xl, xr = av + i * dx, av + (i + 1) * dx
                if rule == "left":
                    le[vname] = xl
                    hv = f(le)
                elif rule == "right":
                    le[vname] = xr
                    hv = f(le)
                elif rule == "trap":
                    le[vname] = xl
                    fl = f(le)
                    le[vname] = xr
                    hv = 0.5 * (fl + f(le))
                else:
                    le[vname] = 0.5 * (xl + xr)
                    hv = f(le)
                if math.isfinite(hv):
                    total += hv * dx
                    rects.append((min(xl, xr), min(0.0, hv), abs(dx), abs(hv)))
            return SolvedNode(id=nid, op=op, kind="analytic", value=total, rects=rects)
        g_node = solved.get(str(node["g_id"])) if node.get("g_id") else None
        gf = compile_safe_geom_expr(str(g_node.extra["expr"])) if (g_node and "expr" in g_node.extra) else None
        ns, dx, top, bot, total = 120, (bv - av) / 120, [], [], 0.0
        for i in range(ns + 1):
            xv = av + i * dx
            le[vname] = xv
            fv, gv = f(le), (gf(le) if gf else 0.0)
            if math.isfinite(fv) and math.isfinite(gv):
                top.append((xv, fv))
                bot.append((xv, gv))
                total += (0.5 if i in (0, ns) else 1.0) * (fv - gv) * dx
        return SolvedNode(id=nid, op=op, kind="analytic", value=total, pts=top + list(reversed(bot)))
    if op == "slope_field":
        dy_fn = compile_safe_geom_expr(str(node["dy_dx_expr"]))
        xmin, xmax, ymin, ymax = bounds
        nx, ny, le, segs = 14, 10, dict(env), []
        hlen = 0.32 * min((xmax - xmin) / nx, (ymax - ymin) / ny)
        for ix in range(nx + 1):
            le["x"] = xmin + (xmax - xmin) * (ix / nx)
            for iy in range(ny + 1):
                le["y"] = ymin + (ymax - ymin) * (iy / ny)
                sl = dy_fn(le)
                if math.isfinite(sl):
                    ang = math.atan(sl)
                    dx, dy = hlen * math.cos(ang), hlen * math.sin(ang)
                    segs.append([(le["x"] - dx, le["y"] - dy), (le["x"] + dx, le["y"] + dy)])
        if isinstance(node.get("curve_init"), (list, tuple)) and len(node["curve_init"]) == 2:
            cx, cy = _eval_compiled(str(node["curve_init"][0]), env), _eval_compiled(str(node["curve_init"][1]), env)
            if math.isfinite(cx) and math.isfinite(cy):
                curve, hs, xc, yc = [(cx, cy)], (xmax - xmin) / 120.0, cx, cy
                for _ in range(120):
                    if not (xmin <= xc <= xmax and ymin <= yc <= ymax):
                        break
                    le["x"], le["y"] = xc, yc
                    k1 = dy_fn(le)
                    if not math.isfinite(k1):
                        break
                    xc, yc = xc + hs, yc + hs * k1
                    if math.isfinite(yc):
                        curve.append((xc, yc))
                if len(curve) >= 2:
                    segs.append(curve)
        return SolvedNode(id=nid, op=op, kind="analytic", polylines=segs)
    if op == "dist_bar_balance":
        xs = [float(v) for v in node["xs"]]
        ps = [_eval_compiled(str(pex), env) for pex in node["ps_exprs"]]
        bars = [(xv, pv if math.isfinite(pv) else 0.0) for xv, pv in zip(xs, ps)]
        ws = sum(max(0.0, pv) for _, pv in bars)
        exv = sum(xv * pv for xv, pv in bars) / ws if ws > _EPS else 0.0
        return SolvedNode(id=nid, op=op, kind="analytic", value=exv, bars=bars, extra={"show_fulcrum": bool(node.get("show_fulcrum", True)), "discrete_bars": bool(node.get("discrete_bars", False))})
    if op == "heatmap_2d_slice":
        df = compile_safe_geom_expr(str(node["density_expr"]))
        axis = str(node.get("slice_axis") or "x")
        pos_v = float(env.get(str(node.get("slice_pos_param")), 0.0)) if node.get("slice_pos_param") else 0.0
        xmin, xmax, ymin, ymax = bounds
        le, spts = dict(env), []
        lo, hi = (ymin, ymax) if axis == "x" else (xmin, xmax)
        fixed_k, var_k = ("x", "y") if axis == "x" else ("y", "x")
        le[fixed_k] = pos_v
        for i in range(65):
            tv = lo + (hi - lo) * (i / 64.0)
            le[var_k] = tv
            dv = df(le)
            if math.isfinite(dv):
                spts.append((tv, dv))
        return SolvedNode(id=nid, op=op, kind="analytic", polylines=[spts] if len(spts) >= 2 else [])
    return _undef()


def _solve_dag(
    scene: Mapping[str, Any],
    ordered_nodes: Sequence[Mapping[str, Any]],
    raw_params: Mapping[str, Any],
    env_init: Mapping[str, float],
    bounds: tuple[float, float, float, float],
    branch_state: dict[str, tuple[tuple[float, float], tuple[float, float]]],
) -> tuple[dict[str, SolvedNode], dict[str, float]]:
    env = dict(env_init)
    solved: dict[str, SolvedNode] = {}
    for node in ordered_nodes:
        nid, op = str(node["id"]), str(node["op"])
        if op == "locus":
            drv, target_pt = str(node["driver_param"]), str(node["point"])
            p_spec = next((p for p in (scene.get("params") or []) if p.get("name") == drv), None)
            if p_spec is None or p_spec.get("min") is None or p_spec.get("max") is None:
                solved[nid] = SolvedNode(id=nid, op=op, state="undefined", kind="locus")
                continue
            lo, hi = float(p_spec["min"]), float(p_spec["max"])
            samples = max(16, min(240, int(node.get("samples") or 72)))
            idx_t = next((i for i, n in enumerate(ordered_nodes) if str(n["id"]) == target_pt), len(ordered_nodes) - 1)
            sub_nodes = ordered_nodes[: idx_t + 1]
            lpts: list[tuple[float, float]] = []
            local_bs: dict[str, tuple[tuple[float, float], tuple[float, float]]] = {}
            for si in range(samples + 1):
                sub_env = dict(env_init)
                sub_env[drv] = lo + (hi - lo) * (si / samples)
                sub_s, _ = _solve_dag(scene, sub_nodes, raw_params, sub_env, bounds, local_bs)
                pt_s = sub_s.get(target_pt)
                if pt_s is not None and pt_s.state == "ok" and math.isfinite(pt_s.x) and math.isfinite(pt_s.y):
                    lpts.append((pt_s.x, pt_s.y))
            solved[nid] = SolvedNode(id=nid, op=op, kind="locus", pts=lpts)
            continue

        sn = _solve_euclid_op(nid, op, node, env, solved, branch_state)
        if sn is None:
            sn = _solve_analytic_op(nid, op, node, env, raw_params, solved, bounds)
        solved[nid] = sn
        if sn.kind == "point":
            env[f"pt_{nid}_x"], env[f"pt_{nid}_y"] = (sn.x, sn.y) if sn.state == "ok" else (math.nan, math.nan)
        elif sn.kind == "measure" or op in ("riemann_sum", "area_between", "dist_bar_balance", "tangent_secant"):
            env[nid] = sn.value if sn.state == "ok" else math.nan
    return solved, env


def solve_scene(
    scene: Mapping[str, Any],
    overrides: Mapping[str, Any] | None = None,
    branch_state: dict[str, tuple[tuple[float, float], tuple[float, float]]] | None = None,
) -> SolvedScene:
    """Solve a ``lucern.geom.v1`` 2D scene deterministically for given parameter overrides."""
    engine = str(scene.get("engine") or "euclid2d")
    if engine == "spatial3d":
        from .geom_spatial3d import solve_spatial3d_scene
        return solve_spatial3d_scene(scene, overrides=overrides)
    ordered = _toposort_nodes(scene.get("nodes") or [])
    tf = compute_viewport_transform(scene)
    raw_params, env_init = _build_initial_envs(scene, overrides)
    bs = branch_state if branch_state is not None else {}
    solved, env = _solve_dag(scene, ordered, raw_params, env_init, tf.bounds, bs)

    unknown_names = {str(p["name"]) for p in (scene.get("params") or []) if p.get("role") == "unknown_target"}
    readouts_out: list[dict[str, Any]] = []
    for ro in scene.get("readouts") or []:
        skip_ids = ro.get("skip_if_undefined") or []
        has_undef = any(solved.get(str(sid)) is None or solved[str(sid)].state != "ok" for sid in skip_ids)
        expr_str = str(ro["expr"])
        is_masked = bool(ro.get("mask_unknown")) or bool(set(extract_expr_identifiers(expr_str)) & unknown_names)
        if has_undef:
            readouts_out.append({"id": ro["id"], "label_zh": ro["label_zh"], "state": "undefined", "text": str(ro.get("fallback_zh") or "未定义"), "masked": is_masked})
            continue
        val = _eval_compiled(expr_str, env)
        if is_masked:
            readouts_out.append({"id": ro["id"], "label_zh": ro["label_zh"], "state": "masked", "text": "?", "value": val, "masked": True})
        elif not math.isfinite(val):
            readouts_out.append({"id": ro["id"], "label_zh": ro["label_zh"], "state": "undefined", "text": str(ro.get("fallback_zh") or "未定义"), "masked": False})
        else:
            if abs(val) < 1e-11:
                val = 0.0
            prec, unit = int(ro.get("precision", 2)), str(ro.get("unit") or "")
            readouts_out.append({"id": ro["id"], "label_zh": ro["label_zh"], "state": "ok", "value": val, "text": f"{val:.{prec}f}{unit}", "masked": False})

    return SolvedScene(
        scene_id=str(scene.get("scene_id") or ""), engine=engine, raw_params=raw_params,
        env=env, nodes=solved, order=tuple(str(n["id"]) for n in ordered),
        transform=tf, readouts=readouts_out, branch_state=bs,
    )


def _match_when(when: Sequence[Mapping[str, Any]], raw_params: Mapping[str, Any]) -> bool:
    for cond in when:
        op, expected, actual = str(cond["op"]), cond["value"], raw_params.get(str(cond["param"]))
        tol = float(cond.get("tol", 1e-9))
        if isinstance(expected, (str, bool)) or isinstance(actual, (str, bool)):
            if (op == "eq" and actual != expected) or (op == "ne" and actual == expected):
                return False
        else:
            fa, fe = float(actual), float(expected)  # type: ignore[arg-type]
            if (
                (op == "eq" and abs(fa - fe) > tol) or (op == "ne" and abs(fa - fe) <= tol)
                or (op == "lt" and not fa < fe) or (op == "le" and not fa <= fe)
                or (op == "gt" and not fa > fe) or (op == "ge" and not fa >= fe)
            ):
                return False
    return True


def _default_param_grid(scene: Mapping[str, Any]) -> list[dict[str, Any]]:
    params = scene.get("params") or []
    base = {str(p["name"]): p["initial"] for p in params}
    grid: list[dict[str, Any]] = [dict(base)]
    for ck in ("presets", "branches", "witness_family"):
        for item in scene.get(ck) or []:
            if isinstance(item.get("values"), Mapping) and item["values"]:
                grid.append({**base, **item["values"]})
    for p in params:
        name, kind = str(p["name"]), str(p["kind"])
        if kind in ("float", "int"):
            for bk in ("min", "max"):
                if p.get(bk) is not None:
                    grid.append({**base, name: p[bk]})
        elif kind == "enum":
            for opt in p.get("options") or []:
                grid.append({**base, name: opt["value"]})
        elif kind == "bool":
            grid.extend(({**base, name: False}, {**base, name: True}))

    dedup: list[dict[str, Any]] = []
    seen: set[tuple[tuple[str, str], ...]] = set()
    for g in grid:
        key = tuple(sorted((k, repr(v)) for k, v in g.items()))
        if key not in seen:
            seen.add(key); dedup.append(g)
    return dedup


@dataclass(frozen=True, slots=True)
class InvariantReport:
    ok: bool; max_residual: float; out_of_bounds: int; nan_count: int; checked_grid_count: int
    errors: tuple[str, ...] = ()
    def __bool__(self) -> bool: return self.ok
    def __getitem__(self, key: str) -> Any: return getattr(self, key)
    def get(self, key: str, default: Any = None) -> Any: return getattr(self, key, default)
    def __iter__(self) -> Iterator[str]:
        return iter(("ok", "max_residual", "out_of_bounds", "nan_count", "checked_grid_count", "errors"))


def verify_scene_invariants(
    scene: Mapping[str, Any],
    param_grid: Sequence[Mapping[str, Any]] | None = None,
) -> InvariantReport:
    """Verify invariants, 0 NaNs, and 0 out-of-bounds geometry/labels across ``param_grid``."""
    if str(scene.get("engine") or "") == "spatial3d":
        from .geom_spatial3d import verify_spatial3d_invariants
        return verify_spatial3d_invariants(scene, param_grid=param_grid)
    grid = list(param_grid) if param_grid is not None else _default_param_grid(scene)
    errors: list[str] = []
    max_residual, oob_count, nan_count = 0.0, 0, 0
    branch_state: dict[str, tuple[tuple[float, float], tuple[float, float]]] = {}
    vp = scene.get("viewport") or {}
    vw, vh = float(vp.get("width", 640)), float(vp.get("height", 400))
    pad = float(vp.get("padding_px", DEFAULT_PADDING_PX))

    def _check_oob(px: float, py: float, desc: str) -> None:
        nonlocal oob_count
        if px < -1e-6 or px > vw + 1e-6 or py < -1e-6 or py > vh + 1e-6:
            oob_count += 1; errors.append(f"grid[{g_idx}] {desc} OOB ({px:.1f}, {py:.1f})")

    for g_idx, overrides in enumerate(grid):
        sol = solve_scene(scene, overrides=overrides, branch_state=branch_state)
        tf, label_items, segs_px, geom_bboxes = sol.transform, [], [], []

        for n in scene.get("nodes") or []:
            nid = str(n["id"]); sn = sol.nodes.get(nid)
            if sn is None or sn.state != "ok": continue
            hidden = bool(n.get("hidden", False))
            if sn.kind == "point":
                if not (math.isfinite(sn.x) and math.isfinite(sn.y)):
                    nan_count += 1; errors.append(f"grid[{g_idx}] point {nid} non-finite"); continue
                if not hidden:
                    px, py = tf.to_pixel(sn.x, sn.y); geom_bboxes.append((px - 3.0, py - 3.0, px + 3.0, py + 3.0))
                    _check_oob(px, py, f"point {nid}")
                    if n.get("label"): label_items.append(LabelItem(id=nid, text=str(n["label"]), anchor_x=px, anchor_y=py))
            elif sn.kind == "segment" and not hidden:
                p1, p2 = tf.to_pixel(sn.x, sn.y), tf.to_pixel(sn.x2, sn.y2)
                segs_px.append((p1[0], p1[1], p2[0], p2[1]))
                geom_bboxes.append((min(p1[0], p2[0]), min(p1[1], p2[1]), max(p1[0], p2[0]), max(p1[1], p2[1])))
                _check_oob(p1[0], p1[1], f"segment {nid}"); _check_oob(p2[0], p2[1], f"segment {nid}")
            elif sn.kind == "circle" and not hidden:
                cx, cy = tf.to_pixel(sn.x, sn.y); rpx = sn.r * tf.scale_x
                geom_bboxes.append((cx - rpx, cy - rpx, cx + rpx, cy + rpx))
                _check_oob(cx - rpx, cy - rpx, f"circle {nid}"); _check_oob(cx + rpx, cy + rpx, f"circle {nid}")
            elif sn.kind == "polygon" and not hidden and sn.pts:
                ppts = [tf.to_pixel(wx, wy) for wx, wy in sn.pts]
                for i in range(len(ppts)): segs_px.append((ppts[i][0], ppts[i][1], ppts[(i + 1) % len(ppts)][0], ppts[(i + 1) % len(ppts)][1]))
                xsp, ysp = [p[0] for p in ppts], [p[1] for p in ppts]
                geom_bboxes.append((min(xsp), min(ysp), max(xsp), max(ysp)))
                _check_oob(min(xsp), min(ysp), f"polygon {nid}"); _check_oob(max(xsp), max(ysp), f"polygon {nid}")

        if label_items:
            placed = place_labels(label_items, segs_px, vw, vh, padding_px=pad, geom_bboxes=geom_bboxes)
            vx, vy, vbw, vbh = placed.view_box
            for lbl in placed.labels:
                if lbl.x < vx - 1e-6 or lbl.x + lbl.width > vx + vbw + 1e-6 or lbl.y < vy - 1e-6 or lbl.y + lbl.height > vy + vbh + 1e-6:
                    oob_count += 1; errors.append(f"grid[{g_idx}] label {lbl.id} OOB")

        for ro in sol.readouts:
            if ro.get("state") == "ok" and (ro.get("value") is None or not math.isfinite(float(ro["value"]))):
                nan_count += 1; errors.append(f"grid[{g_idx}] readout {ro['id']} non-finite")

        for inv in scene.get("invariants") or []:
            skip_ids = inv.get("skip_if_undefined") or []
            if any(sol.nodes.get(str(sid)) is None or sol.nodes[str(sid)].state != "ok" for sid in skip_ids): continue
            if isinstance(inv.get("when"), list) and not _match_when(inv["when"], sol.raw_params): continue
            tol = float(inv.get("tol", 1e-6)); val = _eval_compiled(str(inv["expr"]), sol.env)
            if not math.isfinite(val):
                nan_count += 1; errors.append(f"grid[{g_idx}] invariant {inv['name']} NaN/Inf"); continue
            res = abs(val); max_residual = max(max_residual, res)
            if res >= tol: errors.append(f"grid[{g_idx}] invariant {inv['name']} residual {res:.3e} >= {tol:.3e}")

    return InvariantReport(
        ok=(len(errors) == 0), max_residual=max_residual, out_of_bounds=oob_count,
        nan_count=nan_count, checked_grid_count=len(grid), errors=tuple(errors[:32]),
    )


__all__ = [
    "InvariantReport",
    "SolvedNode",
    "SolvedScene",
    "ViewportTransform",
    "compute_viewport_transform",
    "normalize_analytic2d_bounds",
    "normalize_analytic2d_scene_viewport",
    "solve_scene",
    "verify_scene_invariants",
]
