"""Pure-stdlib 3D geometry solver, two-tier exact HLR, sections, and Rodrigues unfold net.

Implements ``lucern.geom.v1`` ``engine == "spatial3d"`` with 0 third-party dependencies:
- Standard world coords, centroid-centered quaternion ortho/perspective + oblique_cavalier
- Two-tier exact HLR (Tier 1 convex face-normal visibility; Tier 2 2D tri-edge split + depth)
- ``plane_3pt`` + ``section_poly`` + ``measure_poly3`` with 0-NaN ``undefined`` propagation
- ``unfold_net`` BFS spanning tree + Rodrigues fold + shortest planar/folded geodesic
- Cross-subject 3D presets (crystal cells, VSEPR, sphere, cylinder/cone, surface_3d, vector3, helix3)
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
import math
import re
from typing import Any

from .geom_expr import compile_safe_geom_expr, extract_expr_identifiers
from .geom_solver import (
    InvariantReport,
    SolvedNode,
    SolvedScene,
    ViewportTransform,
    _build_initial_envs,
    _default_param_grid,
    _eval_compiled,
    _match_when,
)
from .label_placer import DEFAULT_PADDING_PX, LabelItem, place_labels

Vec3 = tuple[float, float, float]
Quat = tuple[float, float, float, float]

_EPS = 1e-9
_PT_COORD3_RE = re.compile(r"^pt_([A-Za-z_][A-Za-z0-9_]{0,31})_[xyz]$")
_CAV_K = 0.5 * math.cos(math.pi * 0.25)
_CAV_NORM = math.sqrt(1.0 + 2.0 * _CAV_K * _CAV_K)
_BASE_Q0: Quat = (0.5, -0.5, -0.5, -0.5)
_REF_KEYS_3D: tuple[str, ...] = ("a", "b", "c", "vertex", "center", "mesh", "plane", "poly", "base_center", "origin", "tip")
_EXPR_KEYS_3D: tuple[str, ...] = ("radius_expr", "height_expr", "r_expr", "pitch_expr", "turns_expr")

def _add(a: Vec3, b: Vec3) -> Vec3: return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def _sub(a: Vec3, b: Vec3) -> Vec3: return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def _mul(a: Vec3, s: float) -> Vec3: return (a[0] * s, a[1] * s, a[2] * s)
def _dot(a: Vec3, b: Vec3) -> float: return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def _cross(a: Vec3, b: Vec3) -> Vec3: return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def _norm(a: Vec3) -> float: return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
def _unit(a: Vec3) -> Vec3:
    n = _norm(a)
    return (a[0] / n, a[1] / n, a[2] / n) if n > 1e-12 else (0.0, 0.0, 1.0)

def _quat_mul(a: Quat, b: Quat) -> Quat:
    return (
        a[0] * b[0] - a[1] * b[1] - a[2] * b[2] - a[3] * b[3],
        a[0] * b[1] + a[1] * b[0] + a[2] * b[3] - a[3] * b[2],
        a[0] * b[2] - a[1] * b[3] + a[2] * b[0] + a[3] * b[1],
        a[0] * b[3] + a[1] * b[2] - a[2] * b[1] + a[3] * b[0],
    )

def _quat_conj(q: Quat) -> Quat: return (q[0], -q[1], -q[2], -q[3])
def _quat_norm(q: Quat) -> Quat:
    n = math.sqrt(sum(c * c for c in q))
    return (q[0] / n, q[1] / n, q[2] / n, q[3] / n) if n > 1e-12 else (1.0, 0.0, 0.0, 0.0)

def _quat_rotate(q: Quat, v: Vec3) -> Vec3:
    qv = (q[1], q[2], q[3])
    t = _mul(_cross(qv, v), 2.0)
    return _add(_add(v, _mul(t, q[0])), _cross(qv, t))

def _rodrigues_vec(v: Vec3, axis_u: Vec3, angle: float) -> Vec3:
    ca, sa = math.cos(angle), math.sin(angle)
    return _add(_add(_mul(v, ca), _mul(_cross(axis_u, v), sa)), _mul(axis_u, _dot(axis_u, v) * (1.0 - ca)))

def _rodrigues_pt(p: Vec3, origin: Vec3, axis_u: Vec3, angle: float) -> Vec3:
    return _add(origin, _rodrigues_vec(_sub(p, origin), axis_u, angle))


@dataclass(frozen=True, slots=True)
class Camera3D:
    mode: str; center: Vec3; quat: Quat; distance: float = 12.8; fov_deg: float = 42.0


def build_camera(vp: Mapping[str, Any], center: Vec3, scale_ref: float = 4.0, quat_override: Quat | None = None) -> Camera3D:
    mode = str(vp.get("projection") or "oblique_cavalier")
    if mode not in ("oblique_cavalier", "ortho", "perspective"): mode = "oblique_cavalier"
    cam_cfg = vp.get("camera") or {}
    yaw = math.radians(float(cam_cfg.get("yaw_deg", 35.0)))
    pitch = math.radians(float(cam_cfg.get("pitch_deg", 25.0)))
    fov = float(cam_cfg.get("fov_deg", 42.0))
    dist = float(cam_cfg.get("distance", max(4.0, 3.2 * scale_ref)))
    if quat_override is not None:
        q = _quat_norm(quat_override)
        if mode == "oblique_cavalier": mode = "ortho"
    else:
        qz: Quat = (math.cos(-0.5 * yaw), 0.0, 0.0, math.sin(-0.5 * yaw))
        qx: Quat = (math.cos(0.5 * pitch), math.sin(0.5 * pitch), 0.0, 0.0)
        q = _quat_norm(_quat_mul(qx, _quat_mul(_BASE_Q0, qz)))
    return Camera3D(mode=mode, center=center, quat=q, distance=dist, fov_deg=fov)


def project_point3(p: Vec3, cam: Camera3D) -> tuple[float, float, float]:
    dx, dy, dz = p[0] - cam.center[0], p[1] - cam.center[1], p[2] - cam.center[2]
    if cam.mode == "oblique_cavalier":
        return (dy - _CAV_K * dx, dz - _CAV_K * dx, (dx + _CAV_K * dy + _CAV_K * dz) / _CAV_NORM)
    xc, yc, zc = _quat_rotate(cam.quat, (dx, dy, dz))
    if cam.mode == "perspective":
        d = max(1e-3, cam.distance)
        f = d / max(0.2 * d, d - zc)
        return (f * xc, f * yc, zc)
    return (xc, yc, zc)


def camera_view_dir(cam: Camera3D) -> Vec3:
    return (1.0, _CAV_K, _CAV_K) if cam.mode == "oblique_cavalier" else _quat_rotate(_quat_conj(cam.quat), (0.0, 0.0, 1.0))


def camera_eye_world(cam: Camera3D) -> Vec3:
    return _add(cam.center, _quat_rotate(_quat_conj(cam.quat), (0.0, 0.0, max(1e-3, cam.distance))))


@dataclass
class Mesh3D:
    preset: str; verts: list[Vec3]; v_names: list[str]; v_labels: list[str]
    edges: list[tuple[int, int, str]]; faces: list[list[int]]
    atoms: list[dict[str, Any]] = field(default_factory=list)
    bonds: list[tuple[int, int]] = field(default_factory=list)
    centroid: Vec3 = (0.0, 0.0, 0.0); show_box_faces: bool = True
    edge_adj_faces: list[list[int]] = field(default_factory=list)
    face_normals: list[Vec3] = field(default_factory=list)
    face_centers: list[Vec3] = field(default_factory=list)
    v_map: dict[str, int] = field(default_factory=dict)

    def finalize(self) -> None:
        pts_c = self.verts if self.verts else [a["pos"] for a in self.atoms]
        if pts_c:
            n = float(len(pts_c))
            self.centroid = (sum(p[0] for p in pts_c) / n, sum(p[1] for p in pts_c) / n, sum(p[2] for p in pts_c) / n)
        self.v_map = {name: i for i, name in enumerate(self.v_names)}
        self.face_normals, self.face_centers = [], []
        for fi, face in enumerate(self.faces):
            fc = tuple(sum(self.verts[vi][k] for vi in face) / len(face) for k in range(3))
            nx = ny = nz = 0.0
            for k in range(len(face)):
                p0, p1 = self.verts[face[k]], self.verts[face[(k + 1) % len(face)]]
                nx += (p0[1] - p1[1]) * (p0[2] + p1[2])
                ny += (p0[2] - p1[2]) * (p0[0] + p1[0])
                nz += (p0[0] - p1[0]) * (p0[1] + p1[1])
            nvec = _unit((nx, ny, nz))
            if _dot(nvec, _sub(fc, self.centroid)) < 0.0:  # type: ignore[arg-type]
                nvec = (-nvec[0], -nvec[1], -nvec[2])
                self.faces[fi] = list(reversed(face))
            self.face_normals.append(nvec); self.face_centers.append(fc)  # type: ignore[arg-type]
        emap = {(min(i, j), max(i, j)): ei for ei, (i, j, _) in enumerate(self.edges)}
        self.edge_adj_faces = [[] for _ in self.edges]
        for fi, face in enumerate(self.faces):
            for k in range(len(face)):
                a, b = face[k], face[(k + 1) % len(face)]
                ei = emap.get((min(a, b), max(a, b)))
                if ei is not None and fi not in self.edge_adj_faces[ei]: self.edge_adj_faces[ei].append(fi)

    def lookup_edge(self, spec: str | Sequence[str]) -> tuple[Vec3, Vec3] | None:
        if isinstance(spec, (list, tuple)) and len(spec) == 2:
            i0, i1 = self.v_map.get(str(spec[0])), self.v_map.get(str(spec[1]))
            return (self.verts[i0], self.verts[i1]) if (i0 is not None and i1 is not None) else None
        s = str(spec or "").strip()
        for n1 in self.v_names:
            if s.startswith(n1) and s[len(n1):] in self.v_map and s[len(n1):] != n1:
                return (self.verts[self.v_map[n1]], self.verts[self.v_map[s[len(n1):]]])
        return None


def _box_mesh(preset: str, lx: float, ly: float, lz: float, show_faces: bool = True) -> Mesh3D:
    verts: list[Vec3] = [(0.0, 0.0, 0.0), (lx, 0.0, 0.0), (lx, ly, 0.0), (0.0, ly, 0.0), (0.0, 0.0, lz), (lx, 0.0, lz), (lx, ly, lz), (0.0, ly, lz)]
    v_names = ["A", "B", "C", "D", "A1", "B1", "C1", "D1"]
    v_labels = ["A", "B", "C", "D", "A_1", "B_1", "C_1", "D_1"]
    edges = [(0, 1, "AB"), (1, 2, "BC"), (2, 3, "CD"), (3, 0, "DA"), (4, 5, "A1B1"), (5, 6, "B1C1"), (6, 7, "C1D1"), (7, 4, "D1A1"), (0, 4, "AA1"), (1, 5, "BB1"), (2, 6, "CC1"), (3, 7, "DD1")]
    faces = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 4, 7, 3], [1, 2, 6, 5], [0, 1, 5, 4], [3, 7, 6, 2]]
    m = Mesh3D(preset=preset, verts=verts, v_names=v_names, v_labels=v_labels, edges=edges, faces=faces, show_box_faces=show_faces)
    m.finalize()
    return m


def _build_polyhedron_mesh(node: Mapping[str, Any]) -> Mesh3D:
    preset, L = str(node.get("preset") or "cube"), float(node.get("size") or 4.0)
    sc = node.get("scale_xyz")
    sx, sy, sz = (float(sc[0]), float(sc[1]), float(sc[2])) if isinstance(sc, (list, tuple)) and len(sc) == 3 else ((1.45, 1.0, 0.85) if preset == "rect_prism" else (1.0, 1.0, 1.0))
    lx, ly, lz = L * sx, L * sy, L * sz
    if preset in ("cube", "rect_prism"):
        return _box_mesh(preset, lx, ly, lz, show_faces=True)
    if preset == "tetrahedron":
        verts: list[Vec3] = [(0.0, 0.0, 0.0), (lx, 0.0, 0.0), (0.5 * lx, math.sqrt(3.0) * 0.5 * ly, 0.0), (0.5 * lx, (math.sqrt(3.0) / 6.0) * ly, math.sqrt(2.0 / 3.0) * lz)]
        m = Mesh3D(preset, verts, ["A", "B", "C", "P"], ["A", "B", "C", "P"], [(0, 1, "AB"), (1, 2, "BC"), (2, 0, "CA"), (0, 3, "AP"), (1, 3, "BP"), (2, 3, "CP")], [[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3]])
        m.finalize(); return m
    if preset == "regular_pyramid":
        verts = [(0.0, 0.0, 0.0), (lx, 0.0, 0.0), (lx, ly, 0.0), (0.0, ly, 0.0), (0.5 * lx, 0.5 * ly, lz)]
        m = Mesh3D(preset, verts, ["A", "B", "C", "D", "P"], ["A", "B", "C", "D", "P"], [(0, 1, "AB"), (1, 2, "BC"), (2, 3, "CD"), (3, 0, "DA"), (0, 4, "AP"), (1, 4, "BP"), (2, 4, "CP"), (3, 4, "DP")], [[0, 3, 2, 1], [0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4]])
        m.finalize(); return m
    if preset == "triangular_prism":
        h3 = math.sqrt(3.0) * 0.5 * ly
        verts = [(0.0, 0.0, 0.0), (lx, 0.0, 0.0), (0.5 * lx, h3, 0.0), (0.0, 0.0, lz), (lx, 0.0, lz), (0.5 * lx, h3, lz)]
        m = Mesh3D(preset, verts, ["A", "B", "C", "A1", "B1", "C1"], ["A", "B", "C", "A_1", "B_1", "C_1"], [(0, 1, "AB"), (1, 2, "BC"), (2, 0, "CA"), (3, 4, "A1B1"), (4, 5, "B1C1"), (5, 3, "C1A1"), (0, 3, "AA1"), (1, 4, "BB1"), (2, 5, "CC1")], [[0, 2, 1], [3, 4, 5], [0, 1, 4, 3], [1, 2, 5, 4], [2, 0, 3, 5]])
        m.finalize(); return m
    if preset == "octahedron":
        c, r = 0.5 * L, 0.5 * L
        verts = [(c + r * sx, c, c), (c - r * sx, c, c), (c, c + r * sy, c), (c, c - r * sy, c), (c, c, c + r * sz), (c, c, c - r * sz)]
        m = Mesh3D(preset, verts, ["E", "W", "N", "S", "T", "B"], ["E", "W", "N", "S", "T", "B"], [(0, 2, "EN"), (2, 1, "NW"), (1, 3, "WS"), (3, 0, "SE"), (0, 4, "ET"), (2, 4, "NT"), (1, 4, "WT"), (3, 4, "ST"), (0, 5, "EB"), (2, 5, "NB"), (1, 5, "WB"), (3, 5, "SB")], [[0, 2, 4], [2, 1, 4], [1, 3, 4], [3, 0, 4], [2, 0, 5], [1, 2, 5], [3, 1, 5], [0, 3, 5]])
        m.finalize(); return m
    if preset in ("nacl_cell", "cscl_cell", "bcc_cell", "fcc_cell", "diamond_cell"):
        m = _box_mesh(preset, lx, ly, lz, show_faces=False)
        corners = [(i * lx, j * ly, k * lz) for i in (0.0, 1.0) for j in (0.0, 1.0) for k in (0.0, 1.0)]
        fc = [(0.5 * lx, 0.5 * ly, 0.0), (0.5 * lx, 0.5 * ly, lz), (0.5 * lx, 0.0, 0.5 * lz), (0.5 * lx, ly, 0.5 * lz), (0.0, 0.5 * ly, 0.5 * lz), (lx, 0.5 * ly, 0.5 * lz)]
        atoms: list[dict[str, Any]] = []
        bonds: list[tuple[int, int]] = []
        if preset == "nacl_cell":
            atoms.extend({"pos": p, "r": 0.13 * L, "tone": "ok", "label": "Cl-"} for p in corners + fc)
            emids = [(0.5 * lx, j * ly, k * lz) for j in (0.0, 1.0) for k in (0.0, 1.0)] + [(i * lx, 0.5 * ly, k * lz) for i in (0.0, 1.0) for k in (0.0, 1.0)] + [(i * lx, j * ly, 0.5 * lz) for i in (0.0, 1.0) for j in (0.0, 1.0)]
            atoms.extend({"pos": p, "r": 0.085 * L, "tone": "accent", "label": "Na+"} for p in emids + [(0.5 * lx, 0.5 * ly, 0.5 * lz)])
            bonds = [(i, j) for i in range(14) for j in range(14, 27) if abs(_norm(_sub(atoms[i]["pos"], atoms[j]["pos"])) - 0.5 * L) < 0.05 * L]
        elif preset in ("cscl_cell", "bcc_cell"):
            lc, lb, tc, tb = ("Cl-", "Cs+", "ok", "accent") if preset == "cscl_cell" else ("M", "M", "info", "accent")
            atoms.extend({"pos": p, "r": 0.12 * L, "tone": tc, "label": lc} for p in corners)
            atoms.append({"pos": (0.5 * lx, 0.5 * ly, 0.5 * lz), "r": 0.13 * L, "tone": tb, "label": lb})
            bonds = [(8, i) for i in range(8)]
        elif preset == "fcc_cell":
            atoms.extend({"pos": p, "r": 0.115 * L, "tone": "info", "label": "M"} for p in corners + fc)
            bonds = [(i, j) for i in range(8) for j in range(8, 14) if abs(_norm(_sub(atoms[i]["pos"], atoms[j]["pos"])) - L / math.sqrt(2.0)) < 0.08 * L]
        else:
            atoms.extend({"pos": p, "r": 0.08 * L, "tone": "ink", "label": "C"} for p in corners + fc)
            tet = [(0.25 * lx, 0.25 * ly, 0.25 * lz), (0.75 * lx, 0.75 * ly, 0.25 * lz), (0.75 * lx, 0.25 * ly, 0.75 * lz), (0.25 * lx, 0.75 * ly, 0.75 * lz)]
            atoms.extend({"pos": p, "r": 0.085 * L, "tone": "accent", "label": "C"} for p in tet)
            dnn = math.sqrt(3.0) * 0.25 * L
            bonds = [(i, j) for i in range(14) for j in range(14, 18) if abs(_norm(_sub(atoms[i]["pos"], atoms[j]["pos"])) - dnn) < 0.05 * L]
        m.atoms, m.bonds = atoms, bonds; return m
    if preset in ("vsepr_ch4", "vsepr_nh3", "vsepr_h2o"):
        d = 0.48 * L
        if preset == "vsepr_ch4":
            atoms = [{"pos": (0.0, 0.0, 0.0), "r": 0.14 * L, "tone": "ink", "label": "C"}]
            dirs: list[Vec3] = [(0.0, 0.0, 1.0), (2.0 * math.sqrt(2.0) / 3.0, 0.0, -1.0 / 3.0), (-math.sqrt(2.0) / 3.0, math.sqrt(6.0) / 3.0, -1.0 / 3.0), (-math.sqrt(2.0) / 3.0, -math.sqrt(6.0) / 3.0, -1.0 / 3.0)]
        elif preset == "vsepr_nh3":
            atoms = [{"pos": (0.0, 0.0, 0.0), "r": 0.14 * L, "tone": "info", "label": "N"}]
            sa = math.sqrt((2.0 / 3.0) * (1.0 - math.cos(math.radians(107.0))))
            ca = math.sqrt(max(0.0, 1.0 - sa * sa))
            dirs = [(sa * math.cos(k * 2.0 * math.pi / 3.0), sa * math.sin(k * 2.0 * math.pi / 3.0), -ca) for k in range(3)]
        else:
            atoms = [{"pos": (0.0, 0.0, 0.0), "r": 0.15 * L, "tone": "risk", "label": "O"}]
            half = math.radians(52.25)
            dirs = [(0.0, math.sin(half), -math.cos(half)), (0.0, -math.sin(half), -math.cos(half))]
        atoms.extend({"pos": _mul(u, d), "r": 0.095 * L, "tone": "accent", "label": "H"} for u in dirs)
        m = Mesh3D(preset, [], [], [], [], [], atoms=atoms, bonds=[(0, i + 1) for i in range(len(dirs))], show_box_faces=False)
        m.finalize(); return m
    atoms = [{"pos": (float(a["pos"][0]), float(a["pos"][1]), float(a["pos"][2])), "r": float(a["r"]), "tone": str(a.get("tone") or "info"), "label": str(a.get("label") or "")} for a in (node.get("atoms") or [])]
    bonds = [(int(b[0]), int(b[1])) for b in (node.get("bonds") or []) if isinstance(b[0], int) and isinstance(b[1], int)]
    m = Mesh3D("custom", [], [], [], [], [], atoms=atoms, bonds=bonds, show_box_faces=False)
    m.finalize(); return m


# ── Two-Tier Exact HLR ────────────────────────────────────────────────────────

@dataclass(frozen=True, slots=True)
class FrontTri:
    p0: tuple[float, float]; p1: tuple[float, float]; p2: tuple[float, float]
    d0: float; d1: float; d2: float; iw0: float; iw1: float; iw2: float; area2: float


def classify_mesh_hlr(mesh: Mesh3D, cam: Camera3D) -> tuple[list[bool], list[bool]]:
    v_dir = camera_view_dir(cam)
    eye = camera_eye_world(cam) if cam.mode == "perspective" else (0.0, 0.0, 0.0)
    face_front = [_dot(n, _sub(eye, fc) if cam.mode == "perspective" else v_dir) > 1e-9 for n, fc in zip(mesh.face_normals, mesh.face_centers)]
    edge_vis = [True if not adj else any(face_front[fi] for fi in adj) for adj in mesh.edge_adj_faces]
    return face_front, edge_vis


def build_front_triangles(meshes: Sequence[Mesh3D], cam: Camera3D) -> list[FrontTri]:
    tris: list[FrontTri] = []
    d_cam = max(1e-3, cam.distance)
    for mesh in meshes:
        if not mesh.show_box_faces or not mesh.faces: continue
        face_front, _ = classify_mesh_hlr(mesh, cam)
        proj = [project_point3(v, cam) for v in mesh.verts]
        for fi, face in enumerate(mesh.faces):
            if not face_front[fi] or len(face) < 3: continue
            u0, v0, d0 = proj[face[0]]
            iw0 = 1.0 / max(0.2 * d_cam, d_cam - d0) if cam.mode == "perspective" else 1.0
            for k in range(1, len(face) - 1):
                u1, v1, d1 = proj[face[k]]; u2, v2, d2 = proj[face[k + 1]]
                area2 = (u1 - u0) * (v2 - v0) - (v1 - v0) * (u2 - u0)
                if abs(area2) < 1e-12: continue
                iw1 = 1.0 / max(0.2 * d_cam, d_cam - d1) if cam.mode == "perspective" else 1.0
                iw2 = 1.0 / max(0.2 * d_cam, d_cam - d2) if cam.mode == "perspective" else 1.0
                tris.append(FrontTri((u0, v0), (u1, v1), (u2, v2), d0, d1, d2, iw0, iw1, iw2, area2))
    return tris


def _seg_intersect_2d_t(ax: float, ay: float, bx: float, by: float, cx: float, cy: float, dx: float, dy: float) -> float | None:
    rx, ry, sx, sy = bx - ax, by - ay, dx - cx, dy - cy
    den = rx * sy - ry * sx
    if abs(den) < 1e-12: return None
    qpx, qpy = cx - ax, cy - ay
    t, u = (qpx * sy - qpy * sx) / den, (qpx * ry - qpy * rx) / den
    return min(1.0, max(0.0, t)) if (-1e-7 <= t <= 1.0 + 1e-7 and -1e-7 <= u <= 1.0 + 1e-7) else None


def _point_occluded_by_tris(um: float, vm: float, dm: float, tris: Sequence[FrontTri], cam: Camera3D) -> bool:
    d_cam = max(1e-3, cam.distance)
    for tr in tris:
        u0, v0 = tr.p0; u1, v1 = tr.p1; u2, v2 = tr.p2; inv_a = 1.0 / tr.area2
        l0 = ((u1 - um) * (v2 - vm) - (v1 - vm) * (u2 - um)) * inv_a
        l1 = ((u2 - um) * (v0 - vm) - (v2 - vm) * (u0 - um)) * inv_a
        l2 = 1.0 - l0 - l1
        if l0 >= -1e-6 and l1 >= -1e-6 and l2 >= -1e-6:
            dtri = (d_cam - (1.0 / max(1e-9, l0 * tr.iw0 + l1 * tr.iw1 + l2 * tr.iw2))) if cam.mode == "perspective" else (l0 * tr.d0 + l1 * tr.d1 + l2 * tr.d2)
            if dtri > dm + 1e-5: return True
    return False


def split_segment_hlr(pa: Vec3, pb: Vec3, cam: Camera3D, tris: Sequence[FrontTri]) -> list[tuple[tuple[float, float], tuple[float, float], str]]:
    ua, va, da = project_point3(pa, cam)
    ub, vb, db = project_point3(pb, cam)
    if not tris: return [((ua, va), (ub, vb), "visible")]
    ts: list[float] = [0.0, 1.0]
    for tr in tris:
        for e0, e1 in ((tr.p0, tr.p1), (tr.p1, tr.p2), (tr.p2, tr.p0)):
            t = _seg_intersect_2d_t(ua, va, ub, vb, e0[0], e0[1], e1[0], e1[1])
            if t is not None: ts.append(t)
    ts.sort()
    dedup = [ts[0]]
    for t in ts[1:]:
        if t - dedup[-1] > 1e-7: dedup.append(t)
    if dedup[-1] < 1.0 - 1e-7: dedup.append(1.0)
    d_cam = max(1e-3, cam.distance)
    iwa = 1.0 / max(0.2 * d_cam, d_cam - da) if cam.mode == "perspective" else 1.0
    iwb = 1.0 / max(0.2 * d_cam, d_cam - db) if cam.mode == "perspective" else 1.0
    raw_subs: list[tuple[tuple[float, float], tuple[float, float], str]] = []
    for k in range(len(dedup) - 1):
        t0, t1 = dedup[k], dedup[k + 1]
        if t1 - t0 <= 1e-7: continue
        tm = 0.5 * (t0 + t1)
        um, vm = ua + tm * (ub - ua), va + tm * (vb - va)
        dm = (d_cam - 1.0 / max(1e-9, (1.0 - tm) * iwa + tm * iwb)) if cam.mode == "perspective" else (da + tm * (db - da))
        st = "hidden" if _point_occluded_by_tris(um, vm, dm, tris, cam) else "visible"
        p0, p1 = (ua + t0 * (ub - ua), va + t0 * (vb - va)), (ua + t1 * (ub - ua), va + t1 * (vb - va))
        if raw_subs and raw_subs[-1][2] == st: raw_subs[-1] = (raw_subs[-1][0], p1, st)
        else: raw_subs.append((p0, p1, st))
    return raw_subs or [((ua, va), (ub, vb), "visible")]


# ── Section, Unfold & Surface Solvers ─────────────────────────────────────────

def _solve_section_poly(mesh: Mesh3D, n_hat: Vec3, d_off: float) -> dict[str, Any] | None:
    if not mesh.edges: return None
    f_vals = [_dot(n_hat, v) - d_off for v in mesh.verts]
    cands: list[Vec3] = []
    for i0, i1, _ in mesh.edges:
        fu, fv, u, v = f_vals[i0], f_vals[i1], mesh.verts[i0], mesh.verts[i1]
        if abs(fu) <= _EPS and abs(fv) <= _EPS: cands.extend((u, v))
        elif abs(fu) <= _EPS: cands.append(u)
        elif abs(fv) <= _EPS: cands.append(v)
        elif fu * fv < 0.0: cands.append(_add(u, _mul(_sub(v, u), fu / (fu - fv))))
    uniq: list[Vec3] = []
    for p in cands:
        if all(_norm(_sub(p, q)) > _EPS for q in uniq): uniq.append(p)
    if len(uniq) < 3: return None
    g: Vec3 = tuple(sum(p[k] for p in uniq) / len(uniq) for k in range(3))  # type: ignore[assignment]
    e_ref: Vec3 = (1.0, 0.0, 0.0) if abs(n_hat[0]) < 0.9 else (0.0, 1.0, 0.0)
    u_hat = _unit(_cross(e_ref, n_hat))
    v_hat = _cross(n_hat, u_hat)
    uv_pts = sorted([(_dot(_sub(p, g), u_hat), _dot(_sub(p, g), v_hat), p) for p in uniq], key=lambda item: math.atan2(item[1], item[0]))
    verts, nv = [item[2] for item in uv_pts], len(uv_pts)
    area = 0.5 * abs(sum(uv_pts[i][0] * uv_pts[(i + 1) % nv][1] - uv_pts[(i + 1) % nv][0] * uv_pts[i][1] for i in range(nv)))
    if area < _EPS: return None
    perim = sum(_norm(_sub(verts[(i + 1) % nv], verts[i])) for i in range(nv))
    return {"pts3d": verts, "nv": nv, "area": area, "perim": perim, "normal": n_hat, "dihedral_deg": math.degrees(math.acos(min(1.0, abs(n_hat[2]))))}


def _pt_in_poly_2d(px: float, py: float, poly: Sequence[tuple[float, float]]) -> bool:
    inside, n = False, len(poly)
    for i in range(n):
        ax, ay = poly[i]; bx, by = poly[(i + 1) % n]
        if ((ay > py) != (by > py)) and (px < (bx - ax) * (py - ay) / (by - ay + 1e-30) + ax): inside = not inside
        dx, dy = bx - ax, by - ay; l2 = dx * dx + dy * dy
        if l2 > 1e-18:
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
            if math.hypot(px - (ax + t * dx), py - (ay + t * dy)) < 1e-6: return True
    return inside


def _solve_unfold_net(mesh: Mesh3D, fold: float, show_geodesic: Any) -> dict[str, Any] | None:
    if not mesh.faces: return None
    nf = len(mesh.faces)
    edge_faces: dict[tuple[int, int], list[int]] = {}
    for fi, face in enumerate(mesh.faces):
        for k in range(len(face)):
            a, b = face[k], face[(k + 1) % len(face)]
            edge_faces.setdefault((min(a, b), max(a, b)), []).append(fi)
    adj: list[list[tuple[int, int, int]]] = [[] for _ in range(nf)]
    for (a, b), flist in edge_faces.items():
        if len(flist) == 2:
            adj[flist[0]].append((flist[1], a, b)); adj[flist[1]].append((flist[0], a, b))
    parent: list[tuple[int, int, int, float] | None] = [None] * nf
    order, visited, q = [0], {0}, deque([0])
    while q:
        p = q.popleft(); np_v = mesh.face_normals[p]
        for c, ha, hb in adj[p]:
            if c in visited: continue
            visited.add(c); nc_v = mesh.face_normals[c]; axis = _unit(_sub(mesh.verts[hb], mesh.verts[ha]))
            phi = math.acos(max(-1.0, min(1.0, _dot(np_v, nc_v))))
            if _dot(_rodrigues_vec(nc_v, axis, phi), np_v) < _dot(_rodrigues_vec(nc_v, axis, -phi), np_v): phi = -phi
            parent[c] = (p, ha, hb, phi); order.append(c); q.append(c)

    def _compute_pose(f_val: float) -> tuple[list[list[Vec3]], list[tuple[Vec3, Vec3]]]:
        chains: list[list[tuple[Vec3, Vec3, float]]] = [[] for _ in range(nf)]
        hinges: list[tuple[Vec3, Vec3]] = []
        f_verts: list[list[Vec3]] = [[] for _ in range(nf)]
        f_verts[0] = [mesh.verts[vi] for vi in mesh.faces[0]]
        for fi in order[1:]:
            info = parent[fi]
            if info is None: continue
            p_idx, ha, hb, phi = info
            chain = list(chains[p_idx])
            h0, h1 = mesh.verts[ha], mesh.verts[hb]
            for org, ax, ang in chain: h0, h1 = _rodrigues_pt(h0, org, ax, ang), _rodrigues_pt(h1, org, ax, ang)
            chain.append((h0, _unit(_sub(h1, h0)), f_val * phi))
            chains[fi] = chain; hinges.append((h0, h1))
            pts_out: list[Vec3] = []
            for vi in mesh.faces[fi]:
                pt = mesh.verts[vi]
                for org, ax, ang in chain: pt = _rodrigues_pt(pt, org, ax, ang)
                pts_out.append(pt)
            f_verts[fi] = pts_out
        return f_verts, hinges

    cur_faces, hinges = _compute_pose(fold)
    geodesic_3d: list[Vec3] = []
    geodesic_len = 0.0
    if show_geodesic:
        flat_faces, _ = _compute_pose(1.0)
        b0 = flat_faces[0]; u0 = _unit(_sub(b0[1], b0[0])); v0 = _cross(mesh.face_normals[0], u0)
        flat_2d = [[(_dot(_sub(p, b0[0]), u0), _dot(_sub(p, b0[0]), v0)) for p in fl] for fl in flat_faces]
        s_spec, e_spec = (show_geodesic.get("start", "A"), show_geodesic.get("end", "C1")) if isinstance(show_geodesic, Mapping) else ("A" if "A" in mesh.v_map else mesh.v_names[0], "C1" if "C1" in mesh.v_map else mesh.v_names[-1])
        def _cands(sp: Any) -> list[tuple[float, float]]:
            if isinstance(sp, (list, tuple)) and len(sp) == 2: return [(float(sp[0]), float(sp[1]))]
            vi = mesh.v_map.get(str(sp))
            return [flat_2d[fi][k] for fi, face in enumerate(mesh.faces) for k, v_idx in enumerate(face) if v_idx == vi] if vi is not None else []
        sc_list, ec_list = _cands(s_spec), _cands(e_spec)
        best_pair: tuple[tuple[float, float], tuple[float, float]] | None = None
        best_dist = math.inf
        for sp in sc_list:
            for ep in ec_list:
                dist = math.hypot(ep[0] - sp[0], ep[1] - sp[1])
                if dist >= 1e-9 and dist < best_dist and all(any(_pt_in_poly_2d(sp[0] + (s / 8.0) * (ep[0] - sp[0]), sp[1] + (s / 8.0) * (ep[1] - sp[1]), fp) for fp in flat_2d) for s in range(1, 8)):
                    best_dist, best_pair = dist, (sp, ep)
        if best_pair is None:
            for sp in sc_list:
                for ep in ec_list:
                    dist = math.hypot(ep[0] - sp[0], ep[1] - sp[1])
                    if dist < best_dist: best_dist, best_pair = dist, (sp, ep)
        if best_pair is not None:
            sp, ep = best_pair; geodesic_len = math.hypot(ep[0] - sp[0], ep[1] - sp[1])
            ts = sorted([0.0, 1.0] + [t for fp in flat_2d for k in range(len(fp)) if (t := _seg_intersect_2d_t(sp[0], sp[1], ep[0], ep[1], fp[k][0], fp[k][1], fp[(k + 1) % len(fp)][0], fp[(k + 1) % len(fp)][1])) is not None])
            dedup = [ts[0]] + [t for i, t in enumerate(ts[1:]) if t - ts[i] > 1e-7]
            for k in range(len(dedup) - 1):
                t0, t1 = dedup[k], dedup[k + 1]
                if t1 - t0 <= 1e-7: continue
                tm = 0.5 * (t0 + t1)
                fk = next((fi for fi, fp in enumerate(flat_2d) if _pt_in_poly_2d(sp[0] + tm * (ep[0] - sp[0]), sp[1] + tm * (ep[1] - sp[1]), fp)), 0)
                f2, f3 = flat_2d[fk], cur_faces[fk]; o2, x2, y2 = f2[0], f2[1], f2[-1]
                e1_2, e2_2 = (x2[0] - o2[0], x2[1] - o2[1]), (y2[0] - o2[0], y2[1] - o2[1])
                det = e1_2[0] * e2_2[1] - e1_2[1] * e2_2[0]
                if abs(det) < 1e-12: continue
                o3, e1_3, e2_3 = f3[0], _sub(f3[1], f3[0]), _sub(f3[-1], f3[0])
                for tv in (t0, t1) if not geodesic_3d else (t1,):
                    px, py = sp[0] + tv * (ep[0] - sp[0]) - o2[0], sp[1] + tv * (ep[1] - sp[1]) - o2[1]
                    ac, bc = (px * e2_2[1] - py * e2_2[0]) / det, (e1_2[0] * py - e1_2[1] * px) / det
                    geodesic_3d.append(_add(o3, _add(_mul(e1_3, ac), _mul(e2_3, bc))))
    return {"faces3d": cur_faces, "hinges": hinges, "geodesic3d": geodesic_3d, "geodesic_len": geodesic_len, "fold": fold}


def _solve_surface_3d(node: Mapping[str, Any], env: Mapping[str, float]) -> dict[str, Any] | None:
    fn = compile_safe_geom_expr(str(node["z_expr"]))
    x0, x1 = float(node["x_range"][0]), float(node["x_range"][1])
    y0, y1 = float(node["y_range"][0]), float(node["y_range"][1])
    g = max(6, min(48, int(node.get("grid") or 18)))
    dx, dy, le = (x1 - x0) / g, (y1 - y0) / g, dict(env)
    grid_pts: list[list[Vec3 | None]] = []
    zvals: list[float] = []
    for iy in range(g + 1):
        le["y"] = y0 + iy * dy
        row: list[Vec3 | None] = []
        for ix in range(g + 1):
            le["x"] = x0 + ix * dx; zv = fn(le)
            if math.isfinite(zv) and abs(zv) < 1e6: row.append((le["x"], le["y"], zv)); zvals.append(zv)
            else: row.append(None)
        grid_pts.append(row)
    if not zvals: return None
    zmin, zmax = min(zvals), max(zvals)
    quads = [(p00, p10, p11, p01, 0.25 * (p00[2] + p10[2] + p11[2] + p01[2])) for iy in range(g) for ix in range(g) if (p00 := grid_pts[iy][ix]) and (p10 := grid_pts[iy][ix + 1]) and (p11 := grid_pts[iy + 1][ix + 1]) and (p01 := grid_pts[iy + 1][ix])]
    contours: list[list[Vec3]] = []
    if node.get("project_contours") and zmax - zmin > 1e-6:
        zf = zmin - 0.12 * (zmax - zmin)
        tbl = {1: ((3, 0),), 2: ((0, 1),), 3: ((3, 1),), 4: ((1, 2),), 6: ((0, 2),), 7: ((3, 2),), 8: ((2, 3),), 9: ((0, 2),), 11: ((1, 2),), 12: ((3, 1),), 13: ((0, 1),), 14: ((3, 0),)}
        for lv_i in range(1, 6):
            lv = zmin + (zmax - zmin) * (lv_i / 6.0)
            for iy in range(g):
                for ix in range(g):
                    q0, q1, q2, q3 = grid_pts[iy][ix], grid_pts[iy][ix + 1], grid_pts[iy + 1][ix + 1], grid_pts[iy + 1][ix]
                    if not (q0 and q1 and q2 and q3): continue
                    v0, v1, v2, v3 = q0[2] - lv, q1[2] - lv, q2[2] - lv, q3[2] - lv
                    code = (1 if v0 > 0 else 0) | (2 if v1 > 0 else 0) | (4 if v2 > 0 else 0) | (8 if v3 > 0 else 0)
                    if code in (0, 15, 5, 10): continue
                    def _ip(a: Vec3, va: float, b: Vec3, vb: float) -> Vec3:
                        t = 0.5 if abs(vb - va) < 1e-12 else max(0.0, min(1.0, -va / (vb - va)))
                        return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), zf)
                    es = (_ip(q0, v0, q1, v1), _ip(q1, v1, q2, v2), _ip(q2, v2, q3, v3), _ip(q3, v3, q0, v0))
                    for ea, eb in tbl.get(code, ()): contours.append([es[ea], es[eb]])
    return {"quads": quads, "contours": contours, "zmin": zmin, "zmax": zmax, "x_range": (x0, x1), "y_range": (y0, y1)}


# ── DAG Topological Sort & Scene Solver ───────────────────────────────────────

def _toposort_nodes_3d(nodes: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    by_id = {str(n["id"]): n for n in nodes}
    node_ids = set(by_id)
    adj: dict[str, list[str]] = {nid: [] for nid in by_id}
    indeg: dict[str, int] = {nid: 0 for nid in by_id}
    for n in nodes:
        nid = str(n["id"]); deps: list[str] = []; seen: set[str] = set()
        def _add_dep(ref: Any) -> None:
            if isinstance(ref, str) and ref in node_ids and ref not in seen: seen.add(ref); deps.append(ref)
        for k in _REF_KEYS_3D: _add_dep(n.get(k))
        for p in n.get("pts") or (): _add_dep(p)
        exprs = ([n[c] for c in ("x", "y", "z") if isinstance(n.get(c), str)] if n.get("op") == "point3_expr" else []) + [n[k] for k in _EXPR_KEYS_3D if isinstance(n.get(k), str)]
        for ex in exprs:
            for ident in extract_expr_identifiers(ex):
                m = _PT_COORD3_RE.match(ident); _add_dep(m.group(1) if m else ident)
        if isinstance(n.get("z_expr"), str):
            for ident in extract_expr_identifiers(n["z_expr"]):
                if ident not in ("x", "y"): m = _PT_COORD3_RE.match(ident); _add_dep(m.group(1) if m else ident)
        for dep in deps:
            if dep == nid: raise ValueError(f"Cycle detected involving node {nid!r}")
            adj[dep].append(nid); indeg[nid] += 1
    q: deque[str] = deque(str(n["id"]) for n in nodes if indeg[str(n["id"])] == 0)
    ordered: list[Mapping[str, Any]] = []
    while q:
        cur = q.popleft(); ordered.append(by_id[cur])
        for nxt in adj[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0: q.append(nxt)
    if len(ordered) != len(nodes): raise ValueError("Cycle detected in spatial3d scene node dependency graph")
    return ordered


def _poly_volume(mesh: Mesh3D) -> float:
    return abs(sum(_dot(mesh.verts[f[0]], _cross(mesh.verts[f[k]], mesh.verts[f[k + 1]])) for f in mesh.faces if len(f) >= 3 for k in range(1, len(f) - 1))) / 6.0


def _collect_3d_points(solved: Mapping[str, SolvedNode], scene: Mapping[str, Any]) -> tuple[list[Vec3], Vec3, float]:
    pts: list[Vec3] = []
    cmesh: Mesh3D | None = None
    for sn in solved.values():
        if sn.state != "ok": continue
        if sn.kind == "polyhedron":
            m: Mesh3D = sn.extra["mesh"]
            if cmesh is None: cmesh = m
            pts.extend(m.verts); pts.extend(a["pos"] for a in m.atoms)
        elif sn.kind == "point3": pts.append(sn.extra["pos3"])
        elif sn.kind in ("segment3", "vector3"): pts.extend((sn.extra["a3"], sn.extra["b3"]))
        elif sn.kind in ("polygon3", "helix3"): pts.extend(sn.extra["pts3d"])
        elif sn.kind == "sphere":
            c, r = sn.extra["center3"], sn.r
            pts.extend(_add(c, (sx * r, sy * r, sz * r)) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1))
        elif sn.kind == "cylinder_cone":
            bc, r, h = sn.extra["base3"], sn.r, sn.extra["height"]
            pts.extend(_add(bc, (sx * r, sy * r, z)) for sx in (-1, 1) for sy in (-1, 1) for z in (0.0, h))
        elif sn.kind == "surface_3d":
            sd = sn.extra["surface"]; x0, x1 = sd["x_range"]; y0, y1 = sd["y_range"]; z0, z1 = sd["zmin"], sd["zmax"]
            pts.extend((x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1))
        elif sn.kind == "unfold_net":
            for fl in sn.extra["unfold"]["faces3d"]: pts.extend(fl)
    wb = (scene.get("viewport") or {}).get("world_box")
    if isinstance(wb, (list, tuple)) and len(wb) == 6:
        x0, x1, y0, y1, z0, z1 = (float(v) for v in wb)
        pts.extend((x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1))
    elif isinstance(wb, (int, float)) and not isinstance(wb, bool) and float(wb) > 0:
        lw = float(wb)
        pts.extend((x, y, z) for x in (0.0, lw) for y in (0.0, lw) for z in (0.0, lw))
    if not pts: return [(0.0, 0.0, 0.0)], (0.0, 0.0, 0.0), 4.0
    center = cmesh.centroid if cmesh is not None else tuple(sum(p[k] for p in pts) / len(pts) for k in range(3))  # type: ignore[assignment]
    span = max(max(p[k] for p in pts) - min(p[k] for p in pts) for k in range(3))
    return pts, center, max(1.0, span)  # type: ignore[return-value]


def compute_spatial3d_transform(scene: Mapping[str, Any], solved: Mapping[str, SolvedNode], quat_override: Quat | None = None) -> tuple[Camera3D, ViewportTransform]:
    vp = scene.get("viewport") or {}
    w, h = float(vp.get("width", 640)), float(vp.get("height", 400))
    pad = max(DEFAULT_PADDING_PX, float(vp.get("padding_px", DEFAULT_PADDING_PX)))
    pts, center, span = _collect_3d_points(solved, scene)
    cam = build_camera(vp, center, scale_ref=span, quat_override=quat_override)
    proj = [project_point3(p, cam) for p in pts]
    us, vs = [p[0] for p in proj], [p[1] for p in proj]
    umin, umax, vmin, vmax = min(us), max(us), min(vs), max(vs)
    inner_w, inner_h = max(1.0, w - 2.0 * pad), max(1.0, h - 2.0 * pad)
    scale = min(inner_w / max(1e-4, umax - umin), inner_h / max(1e-4, vmax - vmin))
    umid, vmid = 0.5 * (umin + umax), 0.5 * (vmin + vmax)
    hu, hv = 0.5 * (inner_w / scale), 0.5 * (inner_h / scale)
    tf = ViewportTransform("spatial3d", w, h, pad, (umid - hu, umid + hu, vmid - hv, vmid + hv), scale, scale, umid, vmid)
    return cam, tf


def solve_spatial3d_scene(scene: Mapping[str, Any], overrides: Mapping[str, Any] | None = None, quat_override: Quat | None = None) -> SolvedScene:
    """Solve a ``lucern.geom.v1`` ``spatial3d`` scene deterministically."""
    ordered = _toposort_nodes_3d(scene.get("nodes") or [])
    raw_params, env = _build_initial_envs(scene, overrides)
    solved: dict[str, SolvedNode] = {}
    def _pt3(ref: str) -> Vec3 | None:
        sn = solved.get(ref); return sn.extra.get("pos3") if (sn is not None and sn.state == "ok") else None

    for node in ordered:
        nid, op = str(node["id"]), str(node["op"])
        if op == "polyhedron":
            solved[nid] = SolvedNode(nid, op, kind="polyhedron", extra={"mesh": _build_polyhedron_mesh(node), "label_vertices": bool(node.get("label_vertices", True)), "hlr_dashed": bool(node.get("hlr_dashed", True))})
        elif op in ("point3_free", "point3_expr"):
            px, py, pz = (float(node["x"]), float(node["y"]), float(node["z"])) if op == "point3_free" else (_eval_compiled(str(node["x"]), env), _eval_compiled(str(node["y"]), env), _eval_compiled(str(node["z"]), env))
            if math.isfinite(px) and math.isfinite(py) and math.isfinite(pz):
                solved[nid] = SolvedNode(nid, op, kind="point3", x=px, y=py, extra={"pos3": (px, py, pz)})
                env[f"pt_{nid}_x"], env[f"pt_{nid}_y"], env[f"pt_{nid}_z"] = px, py, pz
            else:
                solved[nid] = SolvedNode(nid, op, state="undefined", kind="point3")
                env[f"pt_{nid}_x"] = env[f"pt_{nid}_y"] = env[f"pt_{nid}_z"] = math.nan
        elif op == "point3_on_edge":
            ms, t = solved.get(str(node["mesh"])), float(env.get(str(node["t_param"]), math.nan))
            espec = node.get("edge")
            if node.get("edge_param"):
                ev = str(raw_params.get(str(node["edge_param"]), "")); emap = node.get("edge_map") or {}
                espec = emap.get(ev, ev) if isinstance(emap, Mapping) else ev
            epair = ms.extra["mesh"].lookup_edge(espec) if (ms and ms.state == "ok" and ms.kind == "polyhedron") else None
            if epair is None or not math.isfinite(t):
                solved[nid] = SolvedNode(nid, op, state="undefined", kind="point3")
                env[f"pt_{nid}_x"] = env[f"pt_{nid}_y"] = env[f"pt_{nid}_z"] = math.nan
            else:
                tc = max(0.0, min(1.0, t)); u, v = epair
                pos = (u[0] + tc * (v[0] - u[0]), u[1] + tc * (v[1] - u[1]), u[2] + tc * (v[2] - u[2]))
                solved[nid] = SolvedNode(nid, op, kind="point3", x=pos[0], y=pos[1], extra={"pos3": pos, "edge_pair": epair})
                env[f"pt_{nid}_x"], env[f"pt_{nid}_y"], env[f"pt_{nid}_z"] = pos
        elif op in ("segment3", "vector3"):
            ka, kb = ("a", "b") if op == "segment3" else ("origin", "tip")
            pa, pb = _pt3(str(node[ka])), _pt3(str(node[kb]))
            solved[nid] = SolvedNode(nid, op, state="undefined", kind=op) if (pa is None or pb is None or (op == "vector3" and _norm(_sub(pb, pa)) < _EPS)) else SolvedNode(nid, op, kind=op, extra={"a3": pa, "b3": pb})
        elif op == "polygon3":
            pts3 = [_pt3(str(pid)) for pid in (node.get("pts") or [])]
            solved[nid] = SolvedNode(nid, op, state="undefined", kind="polygon3") if (len(pts3) < 3 or any(p is None for p in pts3)) else SolvedNode(nid, op, kind="polygon3", extra={"pts3d": [p for p in pts3 if p is not None]})
        elif op == "plane_3pt":
            pa, pb, pc = _pt3(str(node["a"])), _pt3(str(node["b"])), _pt3(str(node["c"]))
            nvec = _cross(_sub(pb, pa), _sub(pc, pa)) if (pa and pb and pc) else (0.0, 0.0, 0.0)
            nl = _norm(nvec)
            if nl < _EPS or pa is None:
                solved[nid] = SolvedNode(nid, op, state="undefined", kind="plane_3pt")
            else:
                nh = (nvec[0] / nl, nvec[1] / nl, nvec[2] / nl)
                solved[nid] = SolvedNode(nid, op, kind="plane_3pt", extra={"normal": nh, "d": _dot(nh, pa), "origin": pa})
        elif op == "section_poly":
            ms, pl = solved.get(str(node["mesh"])), solved.get(str(node["plane"]))
            sec = _solve_section_poly(ms.extra["mesh"], pl.extra["normal"], pl.extra["d"]) if (ms and pl and ms.state == "ok" and pl.state == "ok" and ms.kind == "polyhedron") else None
            if sec is None: solved[nid] = SolvedNode(nid, op, state="undefined", kind="section_poly")
            else:
                sec["hlr_split"] = bool(node.get("hlr_split", True))
                solved[nid] = SolvedNode(nid, op, kind="section_poly", value=sec["area"], extra=sec)
        elif op == "measure_poly3":
            ps, prop = solved.get(str(node["poly"])), str(node["prop"])
            val = math.nan
            if ps is not None and ps.state == "ok":
                if ps.kind == "section_poly":
                    val = float(ps.extra["area"]) if prop == "area" else float(ps.extra["perim"]) if prop in ("perimeter", "perim") else float(ps.extra["nv"]) if prop in ("nv", "n_vertices") else float(ps.extra["dihedral_deg"]) if prop == "dihedral_deg" else 0.0 if prop == "volume" else math.nan
                elif ps.kind == "polyhedron" and prop == "volume": val = _poly_volume(ps.extra["mesh"])
                elif ps.kind == "polygon3":
                    p3 = ps.extra["pts3d"]
                    val = sum(_norm(_sub(p3[(i + 1) % len(p3)], p3[i])) for i in range(len(p3))) if prop in ("perimeter", "perim") else float(len(p3)) if prop in ("nv", "n_vertices") else math.nan
            solved[nid] = SolvedNode(nid, op, state="ok" if math.isfinite(val) else "undefined", kind="measure", value=val)
            env[nid] = val if math.isfinite(val) else math.nan
        elif op == "measure_dist3":
            pa, pb = _pt3(str(node["a"])), _pt3(str(node["b"]))
            val = _norm(_sub(pb, pa)) if (pa and pb) else math.nan
            solved[nid] = SolvedNode(nid, op, state="ok" if math.isfinite(val) else "undefined", kind="measure", value=val)
            env[nid] = val if math.isfinite(val) else math.nan
        elif op == "measure_angle3_deg":
            pa, pv, pc = _pt3(str(node["a"])), _pt3(str(node["vertex"])), _pt3(str(node["c"]))
            val = math.nan
            if pa and pv and pc:
                u1, u2 = _sub(pa, pv), _sub(pc, pv); n1, n2 = _norm(u1), _norm(u2)
                if n1 >= _EPS and n2 >= _EPS: val = math.degrees(math.acos(max(-1.0, min(1.0, _dot(u1, u2) / (n1 * n2)))))
            solved[nid] = SolvedNode(nid, op, state="ok" if math.isfinite(val) else "undefined", kind="measure", value=val)
            env[nid] = val if math.isfinite(val) else math.nan
        elif op == "unfold_net":
            ms, fv = solved.get(str(node["mesh"])), float(env.get(str(node["fold_param"]), math.nan))
            uf = _solve_unfold_net(ms.extra["mesh"], max(0.0, min(1.0, fv)), node.get("show_geodesic")) if (ms and ms.state == "ok" and ms.kind == "polyhedron" and math.isfinite(fv)) else None
            if uf is None: solved[nid] = SolvedNode(nid, op, state="undefined", kind="unfold_net")
            else:
                solved[nid] = SolvedNode(nid, op, kind="unfold_net", value=uf["geodesic_len"], extra={"unfold": uf})
                if uf["geodesic_len"] > 0.0: env[nid] = uf["geodesic_len"]
        elif op == "sphere":
            ctr, r = _pt3(str(node["center"])), _eval_compiled(str(node["radius_expr"]), env)
            solved[nid] = SolvedNode(nid, op, state="undefined", kind="sphere") if (ctr is None or not math.isfinite(r) or r <= 0.0) else SolvedNode(nid, op, kind="sphere", r=r, extra={"center3": ctr, "wireframe_rings": int(node.get("wireframe_rings", 3))})
        elif op == "cylinder_cone":
            bc, r, h = _pt3(str(node["base_center"])), _eval_compiled(str(node["radius_expr"]), env), _eval_compiled(str(node["height_expr"]), env)
            solved[nid] = SolvedNode(nid, op, state="undefined", kind="cylinder_cone") if (bc is None or not (math.isfinite(r) and math.isfinite(h)) or r <= 0.0 or h <= 0.0) else SolvedNode(nid, op, kind="cylinder_cone", r=r, extra={"kind": str(node["kind"]), "base3": bc, "height": h})
        elif op == "surface_3d":
            sdata = _solve_surface_3d(node, env)
            solved[nid] = SolvedNode(nid, op, state="undefined", kind="surface_3d") if sdata is None else SolvedNode(nid, op, kind="surface_3d", extra={"surface": sdata})
        elif op == "helix3":
            r, pitch, turns = _eval_compiled(str(node["r_expr"]), env), _eval_compiled(str(node["pitch_expr"]), env), _eval_compiled(str(node["turns_expr"]), env)
            if not (math.isfinite(r) and math.isfinite(pitch) and math.isfinite(turns)) or r <= 0.0 or turns <= 0.0:
                solved[nid] = SolvedNode(nid, op, state="undefined", kind="helix3")
            else:
                steps = max(48, min(240, int(round(turns * 40)))); tmax = 2.0 * math.pi * turns
                pts3 = [(r * math.cos(tmax * i / steps), r * math.sin(tmax * i / steps), (pitch / (2.0 * math.pi)) * (tmax * i / steps)) for i in range(steps + 1)]
                solved[nid] = SolvedNode(nid, op, kind="helix3", extra={"pts3d": pts3, "r": r, "pitch": pitch, "turns": turns})

    cam, tf = compute_spatial3d_transform(scene, solved, quat_override=quat_override)
    for sn in solved.values():
        if sn.state != "ok": continue
        if sn.kind == "point3": sn.x, sn.y = project_point3(sn.extra["pos3"], cam)[:2]
        sn.extra["cam"] = cam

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
        if is_masked: readouts_out.append({"id": ro["id"], "label_zh": ro["label_zh"], "state": "masked", "text": "?", "value": val, "masked": True})
        elif not math.isfinite(val): readouts_out.append({"id": ro["id"], "label_zh": ro["label_zh"], "state": "undefined", "text": str(ro.get("fallback_zh") or "未定义"), "masked": False})
        else:
            if abs(val) < 1e-11: val = 0.0
            prec, unit = int(ro.get("precision", 2)), str(ro.get("unit") or "")
            readouts_out.append({"id": ro["id"], "label_zh": ro["label_zh"], "state": "ok", "value": val, "text": f"{val:.{prec}f}{unit}", "masked": False})

    return SolvedScene(str(scene.get("scene_id") or ""), "spatial3d", raw_params, env, solved, tuple(str(n["id"]) for n in ordered), tf, readouts_out, {})


def verify_spatial3d_invariants(scene: Mapping[str, Any], param_grid: Sequence[Mapping[str, Any]] | None = None) -> InvariantReport:
    """Verify invariants, 0 NaNs, and 0 out-of-bounds geometry/labels across ``param_grid``."""
    grid = list(param_grid) if param_grid is not None else _default_param_grid(scene)
    errors: list[str] = []
    max_residual, oob_count, nan_count = 0.0, 0, 0
    vp = scene.get("viewport") or {}
    vw, vh = float(vp.get("width", 640)), float(vp.get("height", 400))
    pad = max(DEFAULT_PADDING_PX, float(vp.get("padding_px", DEFAULT_PADDING_PX)))

    for g_idx, overrides in enumerate(grid):
        sol = solve_spatial3d_scene(scene, overrides=overrides)
        tf, label_items, segs_px, geom_bboxes = sol.transform, [], [], []
        def _check_px(px: float, py: float, desc: str) -> None:
            nonlocal oob_count, nan_count
            if not (math.isfinite(px) and math.isfinite(py)): nan_count += 1; errors.append(f"grid[{g_idx}] {desc} NaN")
            elif px < -1e-6 or px > vw + 1e-6 or py < -1e-6 or py > vh + 1e-6: oob_count += 1; errors.append(f"grid[{g_idx}] {desc} OOB ({px:.1f}, {py:.1f})")

        for n in scene.get("nodes") or []:
            nid = str(n["id"]); sn = sol.nodes.get(nid)
            if sn is None or sn.state != "ok" or n.get("hidden"): continue
            cam: Camera3D = sn.extra["cam"]
            if sn.kind == "point3":
                px, py = tf.to_pixel(sn.x, sn.y); _check_px(px, py, f"point3 {nid}"); geom_bboxes.append((px - 4.0, py - 4.0, px + 4.0, py + 4.0))
                if n.get("label"): label_items.append(LabelItem(id=nid, text=str(n["label"]), anchor_x=px, anchor_y=py, font_size=13.0))
            elif sn.kind == "polyhedron":
                mesh: Mesh3D = sn.extra["mesh"]; ppts = [tf.to_pixel(*project_point3(v, cam)[:2]) for v in mesh.verts]
                for i, (px, py) in enumerate(ppts): _check_px(px, py, f"{nid}.{mesh.v_names[i]}"); geom_bboxes.append((px - 3.0, py - 3.0, px + 3.0, py + 3.0))
                for i0, i1, _ in mesh.edges: segs_px.append((ppts[i0][0], ppts[i0][1], ppts[i1][0], ppts[i1][1]))
                if sn.extra.get("label_vertices") and ppts and not mesh.atoms:
                    cx, cy = sum(p[0] for p in ppts) / len(ppts), sum(p[1] for p in ppts) / len(ppts)
                    for i, (px, py) in enumerate(ppts): label_items.append(LabelItem(id=f"{nid}_{mesh.v_names[i]}", text=mesh.v_labels[i], anchor_x=px, anchor_y=py, outward_dx=px - cx, outward_dy=py - cy, font_size=13.0))
            elif sn.kind == "section_poly":
                ppts = [tf.to_pixel(*project_point3(v, cam)[:2]) for v in sn.extra["pts3d"]]
                for i, (px, py) in enumerate(ppts):
                    _check_px(px, py, f"section {nid}[{i}]"); a, b = ppts[i], ppts[(i + 1) % len(ppts)]; segs_px.append((a[0], a[1], b[0], b[1]))

        if label_items:
            placed = place_labels(label_items, segs_px, vw, vh, padding_px=pad, geom_bboxes=geom_bboxes)
            vx, vy, vbw, vbh = placed.view_box
            if placed.residual_collisions > 0: errors.append(f"grid[{g_idx}] label collisions={placed.residual_collisions}")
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
            tol, val = float(inv.get("tol", 1e-6)), _eval_compiled(str(inv["expr"]), sol.env)
            if not math.isfinite(val): nan_count += 1; errors.append(f"grid[{g_idx}] invariant {inv['name']} NaN/Inf"); continue
            res = abs(val); max_residual = max(max_residual, res)
            if res >= tol: errors.append(f"grid[{g_idx}] invariant {inv['name']} residual {res:.3e} >= {tol:.3e}")

    return InvariantReport(ok=(len(errors) == 0), max_residual=max_residual, out_of_bounds=oob_count, nan_count=nan_count, checked_grid_count=len(grid), errors=tuple(errors[:32]))


__all__ = [
    "Camera3D", "FrontTri", "Mesh3D", "build_camera", "build_front_triangles",
    "camera_eye_world", "camera_view_dir", "classify_mesh_hlr", "compute_spatial3d_transform",
    "project_point3", "solve_spatial3d_scene", "split_segment_hlr", "verify_spatial3d_invariants",
]
