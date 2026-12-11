"""Pure-stdlib static warm-paper SVG compiler for ``lucern.geom.v1`` ``spatial3d`` scenes.

Emits self-contained dual-theme SVG with semantic hex + ``currentColor`` (0 ``var(--``,
0 ``$``, 0 ``feTurbulence``, 0 external URLs except W3C ``xmlns``), layered ``lk3d-*`` groups,
two-tier HLR solid/dashed edges, and ``label_placer`` collision-free labels (font >= 12px).
"""

from __future__ import annotations

from collections.abc import Mapping
import math
from typing import Any

from .geom_spatial3d import (
    Camera3D,
    Mesh3D,
    Vec3,
    build_front_triangles,
    classify_mesh_hlr,
    project_point3,
    solve_spatial3d_scene,
    split_segment_hlr,
)
from .label_placer import DEFAULT_PADDING_PX, LabelItem, place_labels
from .svg_compiler import _PALETTE_DARK, _PALETTE_LIGHT, _esc, _fmt, _format_math_tspans, _tone_hex


def _hex_lerp(c1: str, c2: str, t: float) -> str:
    t = max(0.0, min(1.0, t))
    r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
    r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
    r = int(round(r1 + t * (r2 - r1)))
    g = int(round(g1 + t * (g2 - g1)))
    b = int(round(b1 + t * (b2 - b1)))
    return f"#{r:02x}{g:02x}{b:02x}"


def _poly_d(pts: list[tuple[float, float]], close: bool = False) -> str:
    if len(pts) < 2:
        return ""
    cmds = [f"M{_fmt(pts[0][0])},{_fmt(pts[0][1])}"]
    cmds.extend(f"L{_fmt(x)},{_fmt(y)}" for x, y in pts[1:])
    if close:
        cmds.append("Z")
    return " ".join(cmds)


def _arrow_head(x1: float, y1: float, x2: float, y2: float, color: str, sz: float = 8.0) -> str:
    dx, dy = x2 - x1, y2 - y1
    ln = math.hypot(dx, dy)
    if ln < 2.0:
        return ""
    ux, uy = dx / ln, dy / ln
    nx, ny = -uy, ux
    bx, by = x2 - sz * ux, y2 - sz * uy
    p1x, p1y = bx + 0.45 * sz * nx, by + 0.45 * sz * ny
    p2x, p2y = bx - 0.45 * sz * nx, by - 0.45 * sz * ny
    return f'<polygon points="{_fmt(x2)},{_fmt(y2)} {_fmt(p1x)},{_fmt(p1y)} {_fmt(p2x)},{_fmt(p2y)}" fill="{color}"/>'


def compile_spatial3d_svg(
    scene: Mapping[str, Any],
    theme: str = "light",
    overrides: Mapping[str, Any] | None = None,
) -> str:
    """Compile a ``spatial3d`` ``lucern.geom.v1`` scene into a static SVG string."""
    pal = _PALETTE_DARK if str(theme).strip().lower() == "dark" else _PALETTE_LIGHT
    sol = solve_spatial3d_scene(scene, overrides=overrides)
    tf = sol.transform
    vp = scene.get("viewport") or {}
    w, h = tf.width, tf.height
    pad = max(DEFAULT_PADDING_PX, tf.pad)

    bg_els: list[str] = []
    back_els: list[str] = []
    face_els: list[str] = []
    front_els: list[str] = []
    atom_els: list[str] = []
    pt_els: list[str] = []
    segs_px: list[tuple[float, float, float, float]] = []
    geom_bboxes: list[tuple[float, float, float, float]] = []
    label_items: list[LabelItem] = []

    node_specs = {str(n["id"]): n for n in (scene.get("nodes") or [])}

    # Check which polyhedra are superseded by an active unfold_net node
    unfolded_meshes: set[str] = set()
    cam_ref: Camera3D | None = None
    for nid in sol.order:
        sn = sol.nodes[nid]
        n = node_specs[nid]
        if sn.state != "ok" or n.get("hidden"):
            continue
        if cam_ref is None and "cam" in sn.extra:
            cam_ref = sn.extra["cam"]
        if sn.kind == "unfold_net":
            unfolded_meshes.add(str(n.get("mesh") or ""))

    # Filter active_meshes if unfold_net appeared after polyhedron in order
    active_meshes = [
        sol.nodes[nid].extra["mesh"]
        for nid in sol.order
        if sol.nodes[nid].state == "ok"
        and not node_specs[nid].get("hidden")
        and sol.nodes[nid].kind == "polyhedron"
        and nid not in unfolded_meshes
    ]
    front_tris = build_front_triangles(active_meshes, cam_ref) if cam_ref is not None else []

    def _to_px3(p: Vec3, cam: Camera3D) -> tuple[float, float, float]:
        u, v, d = project_point3(p, cam)
        px, py = tf.to_pixel(u, v)
        return (px, py, d)

    if cam_ref is not None and (vp.get("show_grid") or vp.get("show_axes")):
        span_r = max(1.0, (tf.bounds[1] - tf.bounds[0]) * 0.35)
        if vp.get("show_grid"):
            g_cmds: list[str] = []
            step = max(1.0, round(span_r / 3.0))
            for k in range(-3, 4):
                kv = k * step
                p0 = _to_px3((-3 * step, kv, 0.0), cam_ref)
                p1 = _to_px3((3 * step, kv, 0.0), cam_ref)
                g_cmds.append(f"M{_fmt(p0[0])},{_fmt(p0[1])} L{_fmt(p1[0])},{_fmt(p1[1])}")
                q0 = _to_px3((kv, -3 * step, 0.0), cam_ref)
                q1 = _to_px3((kv, 3 * step, 0.0), cam_ref)
                g_cmds.append(f"M{_fmt(q0[0])},{_fmt(q0[1])} L{_fmt(q1[0])},{_fmt(q1[1])}")
            bg_els.append(f'<path d="{" ".join(g_cmds)}" fill="none" stroke="{pal["grid"]}" stroke-width="1"/>')
        if vp.get("show_axes"):
            o_px = _to_px3((0.0, 0.0, 0.0), cam_ref)
            ax_len = max(1.2, span_r * 0.8)
            for lbl_ax, vec in (("x", (ax_len, 0.0, 0.0)), ("y", (0.0, ax_len, 0.0)), ("z", (0.0, 0.0, ax_len))):
                e_px = _to_px3(vec, cam_ref)
                bg_els.append(
                    f'<line x1="{_fmt(o_px[0])}" y1="{_fmt(o_px[1])}" x2="{_fmt(e_px[0])}" y2="{_fmt(e_px[1])}" '
                    f'stroke="{pal["border_bright"]}" stroke-width="1.2"/>'
                )
                bg_els.append(_arrow_head(o_px[0], o_px[1], e_px[0], e_px[1], pal["border_bright"], sz=6.0))
                label_items.append(LabelItem(id=f"axis_{lbl_ax}", text=lbl_ax, anchor_x=e_px[0], anchor_y=e_px[1], outward_dx=e_px[0] - o_px[0], outward_dy=e_px[1] - o_px[1], font_size=12.0, tone="muted"))

    for nid in sol.order:
        n = node_specs[nid]
        sn = sol.nodes[nid]
        if sn.state != "ok" or n.get("hidden"):
            continue
        cam: Camera3D = sn.extra["cam"]
        color = _tone_hex(pal, n.get("tone"), "ink")
        sw = float(n.get("stroke_w", 2.0))
        fa = float(n.get("fill_alpha", 0.0))

        if sn.kind == "polyhedron":
            mesh: Mesh3D = sn.extra["mesh"]
            if nid not in unfolded_meshes and mesh.verts:
                ppts = [_to_px3(v, cam) for v in mesh.verts]
                face_front, edge_vis = classify_mesh_hlr(mesh, cam)
                if mesh.show_box_faces:
                    face_alpha = fa if fa > 0.0 else 0.06
                    for fi, face in enumerate(mesh.faces):
                        if not face_front[fi]:
                            continue
                        pts_attr = " ".join(f"{_fmt(ppts[vi][0])},{_fmt(ppts[vi][1])}" for vi in face)
                        face_els.append(f'<polygon points="{pts_attr}" fill="{color}" fill-opacity="{_fmt(face_alpha)}" stroke="none"/>')
                hlr_dashed = bool(sn.extra.get("hlr_dashed", True))
                for ei, (i0, i1, _) in enumerate(mesh.edges):
                    a, b = ppts[i0], ppts[i1]
                    segs_px.append((a[0], a[1], b[0], b[1]))
                    geom_bboxes.append((min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])))
                    if edge_vis[ei] or not hlr_dashed:
                        front_els.append(f'<line x1="{_fmt(a[0])}" y1="{_fmt(a[1])}" x2="{_fmt(b[0])}" y2="{_fmt(b[1])}" stroke="{color}" stroke-width="{_fmt(sw)}" stroke-linecap="round"/>')
                    else:
                        back_els.append(f'<line x1="{_fmt(a[0])}" y1="{_fmt(a[1])}" x2="{_fmt(b[0])}" y2="{_fmt(b[1])}" stroke="{pal["muted"]}" stroke-width="{_fmt(max(1.3, sw * 0.78))}" stroke-dasharray="5 4" stroke-linecap="round"/>')
                if sn.extra.get("label_vertices") and not mesh.atoms:
                    cx = sum(p[0] for p in ppts) / len(ppts)
                    cy = sum(p[1] for p in ppts) / len(ppts)
                    for vi, (px, py, _) in enumerate(ppts):
                        pt_els.append(f'<circle cx="{_fmt(px)}" cy="{_fmt(py)}" r="2.6" fill="{color}"/>')
                        label_items.append(LabelItem(id=f"{nid}_{mesh.v_names[vi]}", text=mesh.v_labels[vi], anchor_x=px, anchor_y=py, outward_dx=px - cx, outward_dy=py - cy, font_size=13.0, tone=str(n.get("tone") or "ink")))

            if mesh.atoms:
                # Depth-sort bonds and atoms back-to-front
                render_items: list[tuple[float, str]] = []
                for i0, i1 in mesh.bonds:
                    a0, a1 = mesh.atoms[i0], mesh.atoms[i1]
                    p0, p1 = _to_px3(a0["pos"], cam), _to_px3(a1["pos"], cam)
                    z_mid = 0.5 * (p0[2] + p1[2]) - 1e-4
                    render_items.append((z_mid, f'<line x1="{_fmt(p0[0])}" y1="{_fmt(p0[1])}" x2="{_fmt(p1[0])}" y2="{_fmt(p1[1])}" stroke="{pal["border_bright"]}" stroke-width="2.2" stroke-linecap="round"/>'))
                for ai, at in enumerate(mesh.atoms):
                    px, py, pz = _to_px3(at["pos"], cam)
                    rpx = max(4.5, min(22.0, float(at["r"]) * tf.scale_x))
                    ac = _tone_hex(pal, at.get("tone"), "info")
                    geom_bboxes.append((px - rpx, py - rpx, px + rpx, py + rpx))
                    el = (
                        f'<circle cx="{_fmt(px)}" cy="{_fmt(py)}" r="{_fmt(rpx)}" fill="{ac}" stroke="{pal["surface"]}" stroke-width="1.3"/>'
                        f'<circle cx="{_fmt(px - 0.28 * rpx)}" cy="{_fmt(py - 0.28 * rpx)}" r="{_fmt(max(1.2, 0.24 * rpx))}" fill="{pal["surface"]}" fill-opacity="0.45"/>'
                    )
                    render_items.append((pz, el))
                    if at.get("label") and len(mesh.atoms) <= 9:
                        label_items.append(LabelItem(id=f"{nid}_at{ai}", text=str(at["label"]), anchor_x=px, anchor_y=py, outward_dx=0.0, outward_dy=-1.0, font_size=12.0, tone=str(at.get("tone") or "ink")))
                render_items.sort(key=lambda item: item[0])
                atom_els.extend(item[1] for item in render_items)

        elif sn.kind in ("segment3", "vector3"):
            pa, pb = sn.extra["a3"], sn.extra["b3"]
            subs = split_segment_hlr(pa, pb, cam, front_tris)
            for u0, u1, st in subs:
                p0, p1 = tf.to_pixel(*u0), tf.to_pixel(*u1)
                segs_px.append((p0[0], p0[1], p1[0], p1[1]))
                geom_bboxes.append((min(p0[0], p1[0]), min(p0[1], p1[1]), max(p0[0], p1[0]), max(p0[1], p1[1])))
                if st == "visible" and not n.get("dashed"):
                    front_els.append(f'<line x1="{_fmt(p0[0])}" y1="{_fmt(p0[1])}" x2="{_fmt(p1[0])}" y2="{_fmt(p1[1])}" stroke="{color}" stroke-width="{_fmt(sw)}" stroke-linecap="round"/>')
                else:
                    back_els.append(f'<line x1="{_fmt(p0[0])}" y1="{_fmt(p0[1])}" x2="{_fmt(p1[0])}" y2="{_fmt(p1[1])}" stroke="{color}" stroke-width="{_fmt(max(1.4, sw * 0.82))}" stroke-dasharray="5 4" stroke-linecap="round"/>')
            if sn.kind == "vector3":
                t_a, t_b = _to_px3(pa, cam), _to_px3(pb, cam)
                front_els.append(_arrow_head(t_a[0], t_a[1], t_b[0], t_b[1], color, sz=9.0))

        elif sn.kind in ("section_poly", "polygon3"):
            pts3 = sn.extra["pts3d"]
            ppts = [_to_px3(v, cam) for v in pts3]
            pts_attr = " ".join(f"{_fmt(p[0])},{_fmt(p[1])}" for p in ppts)
            fill_op = fa if fa > 0.0 else (0.22 if sn.kind == "section_poly" else 0.16)
            face_els.append(f'<polygon points="{pts_attr}" fill="{color}" fill-opacity="{_fmt(fill_op)}" stroke="none"/>')
            hlr_split = bool(sn.extra.get("hlr_split", False))
            for i in range(len(pts3)):
                va, vb = pts3[i], pts3[(i + 1) % len(pts3)]
                if hlr_split and front_tris:
                    subs = split_segment_hlr(va, vb, cam, front_tris)
                    for u0, u1, st in subs:
                        p0, p1 = tf.to_pixel(*u0), tf.to_pixel(*u1)
                        segs_px.append((p0[0], p0[1], p1[0], p1[1]))
                        if st == "visible":
                            front_els.append(f'<line x1="{_fmt(p0[0])}" y1="{_fmt(p0[1])}" x2="{_fmt(p1[0])}" y2="{_fmt(p1[1])}" stroke="{color}" stroke-width="{_fmt(sw)}" stroke-linecap="round"/>')
                        else:
                            back_els.append(f'<line x1="{_fmt(p0[0])}" y1="{_fmt(p0[1])}" x2="{_fmt(p1[0])}" y2="{_fmt(p1[1])}" stroke="{color}" stroke-width="{_fmt(max(1.4, sw * 0.85))}" stroke-dasharray="5 4" stroke-linecap="round"/>')
                else:
                    p0, p1 = ppts[i], ppts[(i + 1) % len(ppts)]
                    segs_px.append((p0[0], p0[1], p1[0], p1[1]))
                    front_els.append(f'<line x1="{_fmt(p0[0])}" y1="{_fmt(p0[1])}" x2="{_fmt(p1[0])}" y2="{_fmt(p1[1])}" stroke="{color}" stroke-width="{_fmt(sw)}" stroke-linecap="round"/>')
            geom_bboxes.append((min(p[0] for p in ppts), min(p[1] for p in ppts), max(p[0] for p in ppts), max(p[1] for p in ppts)))

        elif sn.kind == "unfold_net":
            uf = sn.extra["unfold"]
            f_draw: list[tuple[float, list[tuple[float, float]]]] = []
            for fl in uf["faces3d"]:
                pxs = [_to_px3(v, cam) for v in fl]
                zm = sum(p[2] for p in pxs) / len(pxs)
                f_draw.append((zm, [(p[0], p[1]) for p in pxs]))
            f_draw.sort(key=lambda item: item[0])
            for _, p2s in f_draw:
                pts_attr = " ".join(f"{_fmt(x)},{_fmt(y)}" for x, y in p2s)
                face_els.append(f'<polygon points="{pts_attr}" fill="{color}" fill-opacity="{_fmt(fa if fa > 0 else 0.10)}" stroke="{color}" stroke-width="{_fmt(sw)}" stroke-linejoin="round"/>')
                for k in range(len(p2s)):
                    a, b = p2s[k], p2s[(k + 1) % len(p2s)]
                    segs_px.append((a[0], a[1], b[0], b[1]))
                geom_bboxes.append((min(p[0] for p in p2s), min(p[1] for p in p2s), max(p[0] for p in p2s), max(p[1] for p in p2s)))
            for h0, h1 in uf["hinges"]:
                a, b = _to_px3(h0, cam), _to_px3(h1, cam)
                front_els.append(f'<line x1="{_fmt(a[0])}" y1="{_fmt(a[1])}" x2="{_fmt(b[0])}" y2="{_fmt(b[1])}" stroke="{pal["info"]}" stroke-width="1.8" stroke-dasharray="4 3"/>')
            geo = uf["geodesic3d"]
            if len(geo) >= 2:
                g2 = [_to_px3(p, cam)[:2] for p in geo]
                front_els.append(f'<path d="{_poly_d(g2)}" fill="none" stroke="{pal["accent"]}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>')

        elif sn.kind == "sphere":
            ctr3, r = sn.extra["center3"], sn.r
            c_px = _to_px3(ctr3, cam)
            rx_px = r * tf.scale_x
            if cam.mode == "perspective":
                d_c = max(1e-3, cam.distance)
                rx_px *= d_c / max(0.2 * d_c, d_c - c_px[2])
            front_els.append(f'<circle cx="{_fmt(c_px[0])}" cy="{_fmt(c_px[1])}" r="{_fmt(rx_px)}" fill="{color}" fill-opacity="{_fmt(fa if fa > 0 else 0.06)}" stroke="{color}" stroke-width="{_fmt(sw)}"/>')
            geom_bboxes.append((c_px[0] - rx_px, c_px[1] - rx_px, c_px[0] + rx_px, c_px[1] + rx_px))
            rings = ((1, 0, 0, 0, 1, 0), (1, 0, 0, 0, 0, 1), (0, 1, 0, 0, 0, 1))[: max(1, min(3, int(sn.extra.get("wireframe_rings", 3))))]
            for ax1x, ax1y, ax1z, ax2x, ax2y, ax2z in rings:
                ns = 48
                f_seg: list[tuple[float, float]] = []
                b_seg: list[tuple[float, float]] = []
                for k in range(ns + 1):
                    th = 2.0 * math.pi * k / ns
                    ct, st = math.cos(th), math.sin(th)
                    pw = (ctr3[0] + r * (ct * ax1x + st * ax2x), ctr3[1] + r * (ct * ax1y + st * ax2y), ctr3[2] + r * (ct * ax1z + st * ax2z))
                    px, py, pz = _to_px3(pw, cam)
                    if pz >= c_px[2] - 1e-5:
                        if len(b_seg) >= 2: back_els.append(f'<path d="{_poly_d(b_seg)}" fill="none" stroke="{pal["muted"]}" stroke-width="1.2" stroke-dasharray="4 3"/>')
                        b_seg = []
                        f_seg.append((px, py))
                    else:
                        if len(f_seg) >= 2: front_els.append(f'<path d="{_poly_d(f_seg)}" fill="none" stroke="{color}" stroke-width="1.2" stroke-opacity="0.7"/>')
                        f_seg = []
                        b_seg.append((px, py))
                if len(b_seg) >= 2: back_els.append(f'<path d="{_poly_d(b_seg)}" fill="none" stroke="{pal["muted"]}" stroke-width="1.2" stroke-dasharray="4 3"/>')
                if len(f_seg) >= 2: front_els.append(f'<path d="{_poly_d(f_seg)}" fill="none" stroke="{color}" stroke-width="1.2" stroke-opacity="0.7"/>')

        elif sn.kind == "cylinder_cone":
            ckind, bc, r, hh = sn.extra["kind"], sn.extra["base3"], sn.r, sn.extra["height"]
            b_ctr = _to_px3(bc, cam)
            t_ctr = _to_px3((bc[0], bc[1], bc[2] + hh), cam)
            r_top = 0.0 if ckind == "cone" else (0.5 * r if ckind == "frustum" else r)
            for z_off, rad, ctr_d in ((0.0, r, b_ctr[2]), (hh, r_top, t_ctr[2])):
                if rad <= 1e-6:
                    continue
                f_seg, b_seg = [], []
                for k in range(49):
                    th = 2.0 * math.pi * k / 48.0
                    px, py, pz = _to_px3((bc[0] + rad * math.cos(th), bc[1] + rad * math.sin(th), bc[2] + z_off), cam)
                    if pz >= ctr_d - 1e-5 or z_off > 0.0:
                        if len(b_seg) >= 2: back_els.append(f'<path d="{_poly_d(b_seg)}" fill="none" stroke="{pal["muted"]}" stroke-width="{_fmt(sw * 0.85)}" stroke-dasharray="5 4"/>')
                        b_seg = []; f_seg.append((px, py))
                    else:
                        if len(f_seg) >= 2: front_els.append(f'<path d="{_poly_d(f_seg)}" fill="none" stroke="{color}" stroke-width="{_fmt(sw)}"/>')
                        f_seg = []; b_seg.append((px, py))
                if len(b_seg) >= 2: back_els.append(f'<path d="{_poly_d(b_seg)}" fill="none" stroke="{pal["muted"]}" stroke-width="{_fmt(sw * 0.85)}" stroke-dasharray="5 4"/>')
                if len(f_seg) >= 2: front_els.append(f'<path d="{_poly_d(f_seg)}" fill="none" stroke="{color}" stroke-width="{_fmt(sw)}"/>')
            # Silhouette tangent generators in camera xy-plane
            dx, dy = t_ctr[0] - b_ctr[0], t_ctr[1] - b_ctr[1]
            # Find extreme perpendicular projection of base/top points relative to axis
            best_pos = best_neg = None
            max_s, min_s = -math.inf, math.inf
            ax_n = math.hypot(dx, dy)
            nx_p, ny_p = (-dy / ax_n, dx / ax_n) if ax_n > 1e-6 else (1.0, 0.0)
            for k in range(48):
                th = 2.0 * math.pi * k / 48.0
                bp = _to_px3((bc[0] + r * math.cos(th), bc[1] + r * math.sin(th), bc[2]), cam)
                tp = _to_px3((bc[0] + r_top * math.cos(th), bc[1] + r_top * math.sin(th), bc[2] + hh), cam)
                sc = (bp[0] - b_ctr[0]) * nx_p + (bp[1] - b_ctr[1]) * ny_p
                if sc > max_s: max_s, best_pos = sc, (bp, tp)
                if sc < min_s: min_s, best_neg = sc, (bp, tp)
            for pair in (best_pos, best_neg):
                if pair is not None:
                    (bp, tp) = pair
                    front_els.append(f'<line x1="{_fmt(bp[0])}" y1="{_fmt(bp[1])}" x2="{_fmt(tp[0])}" y2="{_fmt(tp[1])}" stroke="{color}" stroke-width="{_fmt(sw)}" stroke-linecap="round"/>')
                    geom_bboxes.append((min(bp[0], tp[0]), min(bp[1], tp[1]), max(bp[0], tp[0]), max(bp[1], tp[1])))

        elif sn.kind == "surface_3d":
            sd = sn.extra["surface"]
            zmin, zmax = sd["zmin"], sd["zmax"]
            dz = max(1e-6, zmax - zmin)
            c_lo, c_hi = pal["info"], pal["accent"]
            q_draw: list[tuple[float, list[tuple[float, float]], str]] = []
            for p00, p10, p11, p01, zm in sd["quads"]:
                pxs = [_to_px3(p, cam) for p in (p00, p10, p11, p01)]
                d_avg = 0.25 * sum(p[2] for p in pxs)
                fill_c = _hex_lerp(c_lo, c_hi, (zm - zmin) / dz)
                q_draw.append((d_avg, [(p[0], p[1]) for p in pxs], fill_c))
            q_draw.sort(key=lambda item: item[0])
            surf_polys = [
                f'<polygon points="{" ".join(f"{_fmt(x)},{_fmt(y)}" for x, y in p2s)}" fill="{fc}"/>'
                for _, p2s, fc in q_draw
            ]
            face_els.append(f'<g fill-opacity="0.72" stroke="{pal["border"]}" stroke-width="0.6">{"".join(surf_polys)}</g>')
            for cseg in sd["contours"]:
                p0, p1 = _to_px3(cseg[0], cam), _to_px3(cseg[1], cam)
                back_els.append(f'<line x1="{_fmt(p0[0])}" y1="{_fmt(p0[1])}" x2="{_fmt(p1[0])}" y2="{_fmt(p1[1])}" stroke="{pal["muted"]}" stroke-width="1.1"/>')

        elif sn.kind == "helix3":
            pts2 = [_to_px3(p, cam)[:2] for p in sn.extra["pts3d"]]
            if len(pts2) >= 2:
                front_els.append(f'<path d="{_poly_d(pts2)}" fill="none" stroke="{color}" stroke-width="{_fmt(sw)}" stroke-linecap="round"/>')
                geom_bboxes.append((min(p[0] for p in pts2), min(p[1] for p in pts2), max(p[0] for p in pts2), max(p[1] for p in pts2)))

        elif sn.kind == "point3":
            px, py = tf.to_pixel(sn.x, sn.y)
            pt_els.append(f'<circle cx="{_fmt(px)}" cy="{_fmt(py)}" r="4.2" fill="{color}" stroke="{pal["surface"]}" stroke-width="1.5"/>')
            geom_bboxes.append((px - 4.2, py - 4.2, px + 4.2, py + 4.2))
            if n.get("label"):
                label_items.append(LabelItem(id=nid, text=str(n["label"]), anchor_x=px, anchor_y=py, outward_dx=0.0, outward_dy=-1.0, font_size=13.0, tone=str(n.get("tone") or "ink"), byrne_ref=str(n.get("byrne_ref") or "")))

    placed = place_labels(label_items, segs_px, w, h, padding_px=pad, geom_bboxes=geom_bboxes)
    vx, vy, vbw, vbh = placed.view_box

    label_els: list[str] = []
    for lbl in placed.labels:
        l_color = _tone_hex(pal, lbl.tone, "ink")
        if lbl.leader_line is not None:
            lx1, ly1, lx2, ly2 = lbl.leader_line
            label_els.append(f'<line x1="{_fmt(lx1)}" y1="{_fmt(ly1)}" x2="{_fmt(lx2)}" y2="{_fmt(ly2)}" stroke="{pal["border_bright"]}" stroke-width="1" stroke-dasharray="3 2"/>')
        ty = lbl.y + lbl.height * 0.72
        label_els.append(
            f'<text x="{_fmt(lbl.cx)}" y="{_fmt(ty)}" text-anchor="middle" '
            f'font-size="{_fmt(max(12.0, lbl.font_size))}" font-weight="600" fill="{l_color}" '
            f'stroke="{pal["surface"]}" stroke-width="3.5" stroke-linejoin="round" paint-order="stroke">'
            f'{_format_math_tspans(lbl.text)}</text>'
        )

    bg_rect = f'<rect x="{_fmt(vx)}" y="{_fmt(vy)}" width="{_fmt(vbw)}" height="{_fmt(vbh)}" fill="{pal["surface"]}" rx="8"/>'
    return "".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" class="ve-svg" data-lucern-theme="semantic-hex-v1" data-engine="spatial3d" '
        f'viewBox="{_fmt(vx)} {_fmt(vy)} {_fmt(vbw)} {_fmt(vbh)}" '
        f'style="color:{pal["ink"]};background:{pal["bg"]};font-family:system-ui,-apple-system,sans-serif">',
        f'<g class="lk3d-bg">{bg_rect}{"".join(bg_els)}</g>',
        f'<g class="lk3d-back">{"".join(back_els)}</g>',
        f'<g class="lk3d-faces">{"".join(face_els)}</g>',
        f'<g class="lk3d-front">{"".join(front_els)}</g>',
        f'<g class="lk3d-atoms">{"".join(atom_els)}</g>',
        f'<g class="lk3d-pts">{"".join(pt_els)}</g>',
        f'<g class="lk3d-labels">{"".join(label_els)}</g>',
        "</svg>",
    ])


__all__ = ["compile_spatial3d_svg"]
