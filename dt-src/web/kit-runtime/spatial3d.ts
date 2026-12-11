import {
  ab, ac, at2, autoBootGeom, buildDagPlan, clampNum, createExprCache,
  createSvgEl, cs, drawPlacedLabels, f1, ga, hasOwn, hy, isArr, isDarkTheme, mkChr, mn, mx, nf, P, PI,
  populateEnvFromParams, qa, resetParamState, rnd, sa, sn, sq, svgCirc, svgLn, svgPath, tc,
  toneVar, type Geom2DHandle, type GeomNodeBase, type LucernGeomSceneV1,
  type MountOptions, type ViewportSpec,
} from "./core";
import { type LabelAnchorInput, type PlacedLabel, type Segment2D } from "./label-placer";

export type Spatial3DInstance = Geom2DHandle;
type V3 = [number, number, number];
type V2 = [number, number];
type Qt = [number, number, number, number];
type PM = "oblique_cavalier" | "ortho" | "perspective";
type VP3 = ViewportSpec & { projection?: PM; camera?: { yaw_deg?: number; pitch_deg?: number; distance?: number }; world_box?: number[] | number };
type At3 = [V3, number, string, string];
type M3 = [V3[], string[], string[], [number, number][], number[][], At3[], [number, number][], V3, boolean, number[][], V3[], V3[]];
type C3 = [PM, V3, Qt, number];
type FT = [V2, V2, V2, number, number, number, number, number, number, number];
type TF = [number, number, number, number, number, number];
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type SN = [number, ...any[]];

const E9 = 1e-9, R = PI / 180, CK = 0.5 * cs(PI * 0.25), CN = sq(1 + 2 * CK * CK), BQ: Qt = [0.5, -0.5, -0.5, -0.5];
const MS = "  03013112  02323202  12310103  ", S2 = sq(2), S3 = sq(3), S = String;
const PM_C = "oblique_cavalier", PM_P = "perspective", PM_O = "ortho", B3: V3[] = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];

const add = (a: V3, b: V3, s = 1): V3 => [a[0] + b[0] * s, a[1] + b[1] * s, a[2] + b[2] * s];
const sub = (a: V3, b: V3): V3 => add(a, b, -1);
const lrp = (a: V3, b: V3, t: number): V3 => add(a, sub(b, a), t);
const dot = (a: V3, b: V3): number => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const crs = (a: V3, b: V3): V3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const ln3 = (a: V3): number => hy(...a);
const un3 = (a: V3): V3 => { const n = hy(...a); return n > 1e-12 ? (a.map((x) => x / n) as V3) : [0, 0, 1]; };
const avg3 = (ps: V3[]): V3 => { let x = 0, y = 0, z = 0; for (const p of ps) { x += p[0]; y += p[1]; z += p[2]; } const k = 1 / mx(1, ps.length); return [x * k, y * k, z * k]; };

const qM = ([a, b, c, d]: Qt, [e, f, g, h]: Qt): Qt => [a * e - b * f - c * g - d * h, a * f + b * e + c * h - d * g, a * g - b * h + c * e + d * f, a * h + b * g - c * f + d * e];
const qN = (q: Qt): Qt => { const n = hy(...q); return n > 1e-12 ? (q.map((x) => x / n) as Qt) : [1, 0, 0, 0]; };
const qR = (q: Qt, v: V3, inv = 0): V3 => { const s = inv ? -1 : 1, u: V3 = [q[1] * s, q[2] * s, q[3] * s], t = crs(u, v); return add(add(v, t, 2 * q[0]), crs(u, t), 2); };
const qA = (u: V3, a: number): Qt => { const s = sn(0.5 * a); return [cs(0.5 * a), u[0] * s, u[1] * s, u[2] * s]; };
const qYP = (yD: number, pD: number): Qt => qN(qM(qA(B3[0], pD * R), qM(BQ, qA(B3[2], -yD * R))));

const invW = (d: number, dC: number, pr: boolean) => (pr ? 1 / mx(0.2 * dC, dC - d) : 1);
const pj3 = (p: V3, c: C3): V3 => {
  const d = sub(p, c[1]);
  if (c[0] === PM_C) return [d[1] - CK * d[0], d[2] - CK * d[0], (d[0] + CK * d[1] + CK * d[2]) / CN];
  const r = qR(c[2], d), ds = mx(1e-3, c[3]), f = ds * invW(r[2], ds, c[0] === PM_P);
  return [f * r[0], f * r[1], r[2]];
};
const px2 = (t: TF, p: V2 | V3): V2 => [t[0] * 0.5 + (p[0] - t[4]) * t[3], t[1] * 0.5 - (p[1] - t[5]) * t[3]];
const px3 = (p: V3, c: C3, t: TF): V3 => { const r = pj3(p, c), q = px2(t, r); return [q[0], q[1], r[2]]; };

function mkM(v: V3[], vN: string[], eS: string, fS: string, at: At3[] = [], bn: [number, number][] = [], sf = true): M3 {
  const ed: [number, number][] = [], fc = fS ? fS.split(",").map((s) => [...s].map(Number)) : [], ctr = avg3(v.length ? v : at.map((a) => a[0]));
  for (let i = 0; i < eS.length; i += 2) ed.push([+eS[i], +eS[i + 1]]);
  const fN: V3[] = [], fC: V3[] = [], adj: number[][] = ed.map(() => []);
  fc.forEach((f, fi) => {
    const fv = avg3(f.map((vi) => v[vi]));
    let nv = un3(crs(sub(v[f[1]], v[f[0]]), sub(v[f[2]], v[f[0]])));
    if (dot(nv, sub(fv, ctr)) < 0) { nv = [-nv[0], -nv[1], -nv[2]]; fc[fi] = [...f].reverse(); }
    fN.push(nv); fC.push(fv);
    f.forEach((a, k) => { const b = f[(k + 1) % f.length], ei = ed.findIndex(([x, y]) => (x === a && y === b) || (x === b && y === a)); if (ei >= 0 && !adj[ei].includes(fi)) adj[ei].push(fi); });
  });
  return [v, vN, vN.map((s) => (s[1] ? s[0] + "_" + s.slice(1) : s)), ed, fc, at, bn, ctr, sf, adj, fN, fC];
}

const P4: Record<string, [number[], string, string, string]> = {
  tetrahedron: [[0, 0, 0, 1, 0, 0, 0.5, S3 * 0.5, 0, 0.5, S3 / 6, sq(2 / 3)], "A,B,C,P", "011220031323", "021,013,123,203"],
  regular_pyramid: [[0, 0, 0, 1, 0, 0, 1, 1, 0, 0, 1, 0, 0.5, 0.5, 1], "A,B,C,D,P", "0112233004142434", "0321,014,124,234,304"],
  triangular_prism: [[0, 0, 0, 1, 0, 0, 0.5, S3 * 0.5, 0, 0, 0, 1, 1, 0, 1, 0.5, S3 * 0.5, 1], "A,B,C,A1,B1,C1", "011220344553031425", "021,345,0143,1254,2035"],
  octahedron: [[1, 0, 0, -1, 0, 0, 0, 1, 0, 0, -1, 0, 0, 0, 1, 0, 0, -1], "E,W,N,S,T,B", "022113300424143405251535", "024,214,134,304,205,125,315,035"],
};

function buildPoly(nd: GeomNodeBase): M3 {
  const pr = S(nd.preset || "cube"), L = +(nd.size ?? 4) || 4, sc = isArr(nd.scale_xyz) && nd.scale_xyz.length === 3 ? nd.scale_xyz.map(Number) : pr === "rect_prism" ? [1.45, 1, 0.85] : [1, 1, 1], [lx, ly, lz] = sc.map((s) => L * s);
  const V = (x: number, y: number, z: number): V3 => [x * lx, y * ly, z * lz], pk = (a: number[]) => { const r: V3[] = []; for (let i = 0; i < a.length; i += 3) r.push(V(a[i], a[i + 1], a[i + 2])); return r; };
  let v: V3[] = [], vN: string[] = [], eS = "", fS = "", at: At3[] = [], bn: [number, number][] = [], sf = true;
  if (hasOwn(P4, pr)) {
    const [pts, vn, es, fs] = P4[pr]; v = pk(pts); vN = vn.split(","); eS = es; fS = fs;
    if (pr[0] === "o") v = v.map((p) => p.map((q) => 0.5 * (L + q)) as V3);
  } else if (pr.startsWith("vsepr_")) {
    const d = 0.48 * L, k = pr[6], s = k === "c" ? (2 * S2) / 3 : k === "n" ? sq((2 / 3) * (1 - cs(107 * R))) : sn(52.25 * R), c = k === "c" ? 1 / 3 : sq(mx(0, 1 - s * s));
    const dirs: V3[] = k === "h" ? [[0, s, -c], [0, -s, -c]] : (k === "c" ? [[0, 0, 1] as V3] : []).concat([0, 1, 2].map((i) => [s * cs((i * 2 * PI) / 3), s * sn((i * 2 * PI) / 3), -c] as V3));
    at.push([[0, 0, 0], (k === "h" ? 0.15 : 0.14) * L, k === "c" ? "ink" : k === "n" ? "info" : "risk", k === "c" ? "C" : k === "n" ? "N" : "O"]);
    dirs.forEach((u, i) => { at.push([add([0, 0, 0], u, d), 0.095 * L, "accent", "H"]); bn.push([0, i + 1]); }); sf = false;
  } else if (pr === "custom") {
    at = ((nd.atoms as Record<string, unknown>[]) || []).map((a) => [(a.pos as V3) || [0, 0, 0], +(a.r ?? 0.2), S(a.tone || "info"), S(a.label || "")]);
    bn = ((nd.bonds as unknown[][]) || []).filter((b) => typeof b[0] === "number" && typeof b[1] === "number").map((b) => [b[0] as number, b[1] as number]); sf = false;
  } else {
    for (let i = 0; i < 8; i++) v.push(V((i ^ (i >> 1)) & 1, (i >> 1) & 1, i >> 2));
    vN = "A,B,C,D,A1,B1,C1,D1".split(","); eS = "011223304556677404152637"; fS = "0321,4567,0473,1265,0154,3762";
    if (pr.endsWith("_cell")) {
      sf = false; const g3: [V3, number][] = [];
      for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) for (let k = 0; k < 3; k++) g3.push([V(i * 0.5, j * 0.5, k * 0.5), (i & 1) + (j & 1) + (k & 1)]);
      const pA = (fn: (c: number) => boolean, r: number, t: string, l: string) => { for (const [p, c] of g3) if (fn(c)) at.push([p, r * L, t, l]); };
      const lnk = (a: number, b: number, c: number, d: number, ds: number) => { for (let i = a; i < b; i++) for (let j = c; j < d; j++) if (ab(ln3(sub(at[i][0], at[j][0])) - ds) < 0.08 * L) bn.push([i, j]); };
      if (pr[0] === "n") { pA((c) => !(c & 1), 0.13, "ok", "Cl-"); pA((c) => !!(c & 1), 0.085, "accent", "Na+"); lnk(0, 14, 14, 27, 0.5 * L); }
      else if (pr[0] < "d") { const tc_ = pr[0] === "c"; pA((c) => !c, 0.12, tc_ ? "ok" : "info", tc_ ? "Cl-" : "M"); at.push([V(0.5, 0.5, 0.5), 0.13 * L, "accent", tc_ ? "Cs+" : "M"]); for (let i = 0; i < 8; i++) bn.push([8, i]); }
      else { const tm = pr[0] === "f"; for (const tg of [0, 2]) pA((c) => c === tg, tm ? 0.115 : 0.08, tm ? "info" : "ink", tm ? "M" : "C"); if (tm) lnk(0, 8, 8, 14, L / S2); else { pk([0.25, 0.25, 0.25, 0.75, 0.75, 0.25, 0.75, 0.25, 0.75, 0.25, 0.75, 0.75]).forEach((p) => at.push([p, 0.085 * L, "accent", "C"])); lnk(0, 14, 14, 18, S3 * 0.25 * L); } }
    }
  }
  return mkM(v, vN, eS, fS, at, bn, sf);
}

const clsHLR = (m: M3, c: C3): [boolean[], boolean[]] => {
  const vd = c[0] === PM_C ? ([1, CK, CK] as V3) : qR(c[2], [0, 0, 1], 1), eye = add(c[1], qR(c[2], [0, 0, mx(1e-3, c[3])], 1));
  const fF = m[10].map((n, fi) => dot(n, c[0] === PM_P ? sub(eye, m[11][fi]) : vd) > E9);
  return [fF, m[9].map((ad) => !ad.length || ad.some((fi) => fF[fi]))];
};

const c2d = (ax: number, ay: number, bx: number, by: number) => ax * by - ay * bx;
const seg2I = (ax: number, ay: number, bx: number, by: number, cx: number, cy: number, dx: number, dy: number): number | null => {
  const rx = bx - ax, ry = by - ay, sx = dx - cx, sy = dy - cy, dn = c2d(rx, ry, sx, sy);
  if (ab(dn) < 1e-12) return null;
  const qx = cx - ax, qy = cy - ay, t = c2d(qx, qy, sx, sy) / dn, u = c2d(qx, qy, rx, ry) / dn;
  return t >= -1e-7 && t <= 1 + 1e-7 && u >= -1e-7 && u <= 1 + 1e-7 ? clampNum(t, 0, 1) : null;
};

const dedupT = (ts: number[]) => ts.sort((a, b) => a - b).filter((t, i) => !i || t - ts[i - 1] > 1e-7);

function splitHLR(pa: V3, pb: V3, c: C3, tris: FT[]): [V2, V2, boolean][] {
  const [ua, va, da] = pj3(pa, c), [ub, vb, db] = pj3(pb, c);
  if (!tris.length) return [[[ua, va], [ub, vb], true]];
  const ts = [0, 1];
  for (const tr of tris) for (let k = 0; k < 3; k++) { const a = tr[k] as V2, b = tr[(k + 1) % 3] as V2, t = seg2I(ua, va, ub, vb, a[0], a[1], b[0], b[1]); if (t !== null) ts.push(t); }
  const dd = dedupT(ts); if (dd[dd.length - 1] < 1 - 1e-7) dd.push(1);
  const dC = mx(1e-3, c[3]), pr = c[0] === PM_P, iwa = invW(da, dC, pr), iwb = invW(db, dC, pr), out: [V2, V2, boolean][] = [];
  for (let k = 0; k < dd.length - 1; k++) {
    const t0 = dd[k], t1 = dd[k + 1]; if (t1 - t0 <= 1e-7) continue;
    const tm = 0.5 * (t0 + t1), um = ua + tm * (ub - ua), vm = va + tm * (vb - va), dm = pr ? dC - 1 / mx(E9, (1 - tm) * iwa + tm * iwb) : da + tm * (db - da);
    let occ = false;
    for (const tr of tris) {
      const ia = 1 / tr[9], [u0, v0] = tr[0], [u1, v1] = tr[1], [u2, v2] = tr[2];
      const l0 = c2d(u1 - um, v1 - vm, u2 - um, v2 - vm) * ia, l1 = c2d(u2 - um, v2 - vm, u0 - um, v0 - vm) * ia, l2 = 1 - l0 - l1;
      if (l0 >= -1e-6 && l1 >= -1e-6 && l2 >= -1e-6 && (pr ? dC - 1 / mx(E9, l0 * tr[6] + l1 * tr[7] + l2 * tr[8]) : l0 * tr[3] + l1 * tr[4] + l2 * tr[5]) > dm + 1e-5) { occ = true; break; }
    }
    const vis = !occ, p0: V2 = [ua + t0 * (ub - ua), va + t0 * (vb - va)], p1: V2 = [ua + t1 * (ub - ua), va + t1 * (vb - va)];
    if (out.length && out[out.length - 1][2] === vis) out[out.length - 1][1] = p1; else out.push([p0, p1, vis]);
  }
  return out.length ? out : [[[ua, va], [ub, vb], true]];
}

const ptIn2 = (p: V2, pl: V2[]) => pl.every((a, i) => { const b = pl[(i + 1) % pl.length]; return c2d(b[0] - a[0], b[1] - a[1], p[0] - a[0], p[1] - a[1]) >= -1e-6; });
const lp2 = (a: V2, b: V2, t: number): V2 => [a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])];

function solveSec(m: M3, nh: V3, doff: number): [V3[], number, number, number, number] | null {
  if (!m[3].length) return null;
  const fv = m[0].map((v) => dot(nh, v) - doff), cs_: V3[] = [];
  for (const [i0, i1] of m[3]) {
    const fu = fv[i0], fvv = fv[i1], u = m[0][i0], v = m[0][i1];
    if (ab(fu) <= E9) cs_.push(u);
    if (ab(fvv) <= E9) cs_.push(v);
    else if (ab(fu) > E9 && fu * fvv < 0) cs_.push(lrp(u, v, fu / (fu - fvv)));
  }
  const uq: V3[] = []; for (const p of cs_) if (uq.every((q) => ln3(sub(p, q)) > E9)) uq.push(p);
  if (uq.length < 3) return null;
  const g = avg3(uq), uH = un3(crs(B3[+(ab(nh[0]) >= 0.9)], nh)), vH = crs(nh, uH);
  const uv = uq.map((p) => { const d = sub(p, g), x = dot(d, uH), y = dot(d, vH); return [x, y, p, at2(y, x)] as const; }).sort((a, b) => a[3] - b[3]);
  let ar = 0, pr = 0; const nv = uv.length;
  uv.forEach((p, i) => { const q = uv[(i + 1) % nv]; ar += c2d(p[0], p[1], q[0], q[1]); pr += ln3(sub(q[2], p[2])); });
  return (ar = 0.5 * ab(ar)) < E9 ? null : [uv.map((x) => x[2]), ar, pr, nv, ac(mn(1, ab(nh[2]))) / R];
}

function solveUf(m: M3, fold: number, sG: unknown): [V3[][], [V3, V3][], V3[], number] | null {
  const nF = m[4].length; if (!nF) return null;
  const adj: [number, number, number][][] = m[4].map(() => []);
  m[3].forEach(([a, b], ei) => { const fl = m[9][ei]; if (fl.length === 2) { adj[fl[0]].push([fl[1], a, b]); adj[fl[1]].push([fl[0], a, b]); } });
  const par: ([number, number, number, number] | null)[] = Array(nF).fill(null), ord = [0];
  for (let qi = 0; qi < ord.length; qi++) {
    const p = ord[qi], np = m[10][p];
    for (const [c, ha, hb] of adj[p]) {
      if (!c || par[c]) continue;
      const nc = m[10][c], ax = un3(sub(m[0][hb], m[0][ha])); let ph = ac(clampNum(dot(np, nc), -1, 1));
      if (dot(qR(qA(ax, ph), nc), np) < dot(qR(qA(ax, -ph), nc), np)) ph = -ph;
      par[c] = [p, ha, hb, ph]; ord.push(c);
    }
  }
  const pose = (fv: number): [V3[][], [V3, V3][]] => {
    const ch: [V3, Qt][][] = m[4].map(() => []), h: [V3, V3][] = [], fV: V3[][] = [m[4][0].map((vi) => m[0][vi])];
    const ap = (p: V3, cn: [V3, Qt][]) => cn.reduce((r, [o, q]) => add(o, qR(q, sub(r, o))), p);
    for (let oi = 1; oi < ord.length; oi++) {
      const fi = ord[oi], [pI, ha, hb, ph] = par[fi]!, h0 = ap(m[0][ha], ch[pI]), h1 = ap(m[0][hb], ch[pI]);
      const cn: [V3, Qt][] = [...ch[pI], [h0, qA(un3(sub(h1, h0)), fv * ph)]];
      ch[fi] = cn; h.push([h0, h1]); fV[fi] = m[4][fi].map((vi) => ap(m[0][vi], cn));
    }
    return [fV, h];
  };
  const [f3, h] = pose(fold), g3: V3[] = []; let gL = 0;
  if (sG) {
    const flF = fold === 1 ? f3 : pose(1)[0], b0 = flF[0], u0 = un3(sub(b0[1], b0[0])), v0 = crs(m[10][0], u0);
    const fl2: V2[][] = flF.map((fl) => fl.map((p) => [dot(sub(p, b0[0]), u0), dot(sub(p, b0[0]), v0)]));
    const sg = typeof sG === "object" && sG ? (sG as Record<string, unknown>) : null, ix = (n: string) => m[1].indexOf(n);
    const cands = (sp: unknown): V2[] => isArr(sp) && sp.length === 2 ? [[+sp[0], +sp[1]]] : m[4].flatMap((f, fi) => f.flatMap((v, k) => (v === ix(S(sp)) ? [fl2[fi][k]] : [])));
    const scL = cands(sg?.start ?? (ix("A") >= 0 ? "A" : m[1][0])), ecL = cands(sg?.end ?? (ix("C1") >= 0 ? "C1" : m[1][m[1].length - 1]));
    let best: [V2, V2] | null = null, bD = Infinity, fD = Infinity, fb: [V2, V2] | null = null;
    for (const sp of scL) for (const ep of ecL) {
      const d = hy(ep[0] - sp[0], ep[1] - sp[1]);
      if (d < fD) { fD = d; fb = [sp, ep]; }
      if (d >= E9 && d < bD) {
        let ok = true;
        for (let s = 1; ok && s < 8; s++) ok = fl2.some((fp) => ptIn2(lp2(sp, ep, s / 8), fp));
        if (ok) { bD = d; best = [sp, ep]; }
      }
    }
    if ((best ||= fb)) {
      const [sp, ep] = best; gL = hy(ep[0] - sp[0], ep[1] - sp[1]); const ts = [0, 1];
      for (const fp of fl2) fp.forEach((a, k) => { const b = fp[(k + 1) % fp.length], t = seg2I(sp[0], sp[1], ep[0], ep[1], a[0], a[1], b[0], b[1]); if (t !== null) ts.push(t); });
      const dd = dedupT(ts);
      for (let k = 0; k < dd.length - 1; k++) {
        const t0 = dd[k], t1 = dd[k + 1]; if (t1 - t0 <= 1e-7) continue;
        const mid = lp2(sp, ep, 0.5 * (t0 + t1)), fk = mx(0, fl2.findIndex((fp) => ptIn2(mid, fp)));
        const f2 = fl2[fk], f3k = f3[fk], o2 = f2[0], x2 = f2[1], y2 = f2[f2.length - 1], e12 = [x2[0] - o2[0], x2[1] - o2[1]], e22 = [y2[0] - o2[0], y2[1] - o2[1]], dt = c2d(e12[0], e12[1], e22[0], e22[1]);
        if (ab(dt) < 1e-12) continue;
        const o3 = f3k[0], e13 = sub(f3k[1], o3), e23 = sub(f3k[f3k.length - 1], o3);
        for (const tv of g3.length ? [t1] : [t0, t1]) { const [px, py] = lp2(sp, ep, tv), qx = px - o2[0], qy = py - o2[1]; g3.push(add(add(o3, e13, c2d(qx, qy, e22[0], e22[1]) / dt), e23, c2d(e12[0], e12[1], qx, qy) / dt)); }
      }
    }
  }
  return [f3, h, g3, gL];
}

function mountSpatial3D(container: HTMLElement, scene: LucernGeomSceneV1, opts?: MountOptions): Spatial3DInstance {
  const { params, nodes } = scene, vp = scene.viewport as VP3, ec = createExprCache();
  let wNodes = nodes, plan = buildDagPlan(wNodes, ec, true), hasOv = false;
  const ps: Record<string, number | string | boolean> = {};
  resetParamState(params, ps, opts?.overrides);

  const sl = new Map<string, SN>(), ev: Record<string, number> = {}, po3 = new Map<string, V3>();
  const evN = (raw: unknown) => ec.e(raw as string, ev);
  const vw = clampNum(rnd(vp.width || 640), 320, 1200), vh = clampNum(rnd(vp.height || 400), 220, 900), pad = mx(28, clampNum(vp.padding_px ?? 28, 16, 96));
  const initM: PM = vp.projection === PM_O || vp.projection === PM_P ? vp.projection : PM_C;
  const defP = () => (initM[0] === "o" ? "cavalier" : initM[0] === "p" ? "persp" : null);
  let pM: PM = initM, qOvr: Qt | null = null, actP: string | null = defP();
  let cam: C3 = [pM, [0, 0, 0], BQ, 12.8], tf: TF = [vw, vh, pad, 1, 0, 0];
  const defQ = () => qYP(+(vp.camera?.yaw_deg ?? 35), +(vp.camera?.pitch_deg ?? 25)), G = (id: unknown) => sl.get(S(id));

  const solve = () => {
    populateEnvFromParams(params, ps, ev); sl.clear();
    const pts: V3[] = [], box = (x0: number, x1: number, y0: number, y1: number, z0: number, z1: number) => { for (let m = 0; m < 8; m++) pts.push([m & 1 ? x1 : x0, m & 2 ? y1 : y0, m & 4 ? z1 : z0]); };
    let cm: M3 | null = null;
    const pt3 = (id: unknown): V3 | null => { const s = G(id); return s?.[0] === 1 ? s[1] : null; };
    const setPt = (id: string, p?: V3, ep?: [V3, V3]) => {
      const ok = !!(p && nf(p[0] + p[1] + p[2])), pk = "pt_" + id + "_"; if (ok) { sl.set(id, [1, p, ep]); pts.push(p!); }
      ev[pk + "x"] = ok ? p![0] : NaN; ev[pk + "y"] = ok ? p![1] : NaN; ev[pk + "z"] = ok ? p![2] : NaN;
    };

    for (const idx of plan.to) {
      const nd = wNodes[idx], id = nd.id, op = nd.op;
      if (op[4] === "h") { const m = buildPoly(nd); cm ||= m; sl.set(id, [0, m, nd.label_vertices !== false, nd.hlr_dashed !== false]); pts.push(...m[0], ...m[5].map((a) => a[0])); }
      else if (op[0] === "p" && (op[7] === "f" || op[7] === "e")) setPt(id, op[7] === "f" ? (po3.get(id) ?? [+nd.x!, +nd.y!, +nd.z!]) : [evN(nd.x), evN(nd.y), evN(nd.z)]);
      else if (op[7] === "o") {
        const ms = G(nd.mesh), t = +ev[S(nd.t_param ?? "")];
        let esp = nd.edge; if (nd.edge_param) { const evV = S(ps[S(nd.edge_param)] ?? ""), emp = nd.edge_map as Record<string, unknown> | undefined; esp = emp && hasOwn(emp, evV) ? emp[evV] : evV; }
        let ep: [V3, V3] | undefined;
        if (ms?.[0] === 0) {
          const m = ms[1] as M3, vn = m[1], s = S(esp || "").trim();
          let i0 = -1, i1 = -1;
          if (isArr(esp)) { i0 = vn.indexOf(S(esp[0])); i1 = vn.indexOf(S(esp[1])); }
          else for (let k = 0; k < vn.length; k++) { const n1 = vn[k]; if (s.startsWith(n1) && (i1 = vn.indexOf(s.slice(n1.length))) >= 0 && i1 !== k) { i0 = k; break; } }
          if (i0 >= 0 && i1 >= 0) ep = [m[0][i0], m[0][i1]];
        }
        setPt(id, ep && nf(t) ? lrp(ep[0], ep[1], clampNum(t, 0, 1)) : undefined, ep);
      } else if ((op[0] === "s" && op[2] === "g") || op[0] === "v") {
        const isV = op[0] === "v", a = pt3(isV ? nd.origin : nd.a), b = pt3(isV ? nd.tip : nd.b);
        if (a && b && (!isV || ln3(sub(b, a)) >= E9)) { sl.set(id, [isV ? 3 : 2, a, b]); pts.push(a, b); }
      } else if (op[4] === "g") {
        const q = (isArr(nd.pts) ? nd.pts : []).map(pt3); if (q.length >= 3 && q.every(Boolean)) { sl.set(id, [5, q]); pts.push(...(q as V3[])); }
      } else if (op[1] === "l") {
        const pa = pt3(nd.a), pb = pt3(nd.b), pc = pt3(nd.c), nv = pa && pb && pc ? crs(sub(pb, pa), sub(pc, pa)) : ([0, 0, 0] as V3), nl = ln3(nv);
        if (nl >= E9 && pa) sl.set(id, [11, [nv[0] / nl, nv[1] / nl, nv[2] / nl], dot(nv, pa) / nl]);
      } else if (op[2] === "c") {
        const ms = G(nd.mesh), pl = G(nd.plane), sec = ms?.[0] === 0 && pl?.[0] === 11 ? solveSec(ms[1], pl[1], pl[2]) : null;
        if (sec) { sl.set(id, [4, sec, nd.hlr_split !== false]); pts.push(...sec[0]); }
      } else if (op[0] === "m") {
        let v = NaN;
        if (op[8] === "d") { const a = pt3(nd.a), b = pt3(nd.b); if (a && b) v = ln3(sub(b, a)); }
        else if (op[8] === "a") { const a = pt3(nd.a), pv = pt3(nd.vertex), c = pt3(nd.c); if (a && pv && c) { const u1 = sub(a, pv), u2 = sub(c, pv), n1 = ln3(u1), n2 = ln3(u2); if (n1 >= E9 && n2 >= E9) v = ac(clampNum(dot(u1, u2) / (n1 * n2), -1, 1)) / R; } }
        else {
          const p = G(nd.poly), pr = S(nd.prop);
          if (p?.[0] === 4) v = pr === "volume" ? 0 : (p[1][" apnd".indexOf(pr[0])] ?? NaN);
          else if (p?.[0] === 0 && pr[0] === "v") { let sm = 0; const m = p[1] as M3; m[4].forEach((f) => { for (let k = 1; k < f.length - 1; k++) sm += dot(m[0][f[0]], crs(m[0][f[k]], m[0][f[k + 1]])); }); v = ab(sm) / 6; }
          else if (p?.[0] === 5) { const q = p[1] as V3[]; v = pr[0] === "p" ? q.reduce((a, r, i) => a + ln3(sub(q[(i + 1) % q.length], r)), 0) : pr[0] === "n" ? q.length : NaN; }
        }
        if (nf(v)) sl.set(id, [11]); ev[id] = nf(v) ? v : NaN;
      } else if (op[0] === "u") {
        const ms = G(nd.mesh), fv = +ev[S(nd.fold_param ?? "")], uf = ms?.[0] === 0 && nf(fv) ? solveUf(ms[1], clampNum(fv, 0, 1), nd.show_geodesic) : null;
        if (uf) { sl.set(id, [6, uf]); uf[0].forEach((f) => pts.push(...f)); if (uf[3] > 0) ev[id] = uf[3]; }
      } else if (op[2] === "h" || op[0] === "c") {
        const isS = op[0] === "s", p = pt3(nd[isS ? "center" : "base_center"]), r = evN(nd.radius_expr), h = isS ? clampNum(rnd(+(nd.wireframe_rings ?? 3)), 1, 3) : evN(nd.height_expr);
        if (p && nf(r + h) && r > 0 && h > 0) { sl.set(id, [isS ? 7 : 8, p, r, h, S(nd.kind)]); box(p[0] - r, p[0] + r, p[1] - r, p[1] + r, isS ? p[2] - r : p[2], p[2] + (isS ? r : h)); }
      } else if (op[2] === "r") {
        const [x0, x1] = (nd.x_range as number[]).map(Number), [y0, y1] = (nd.y_range as number[]).map(Number), g = clampNum(rnd(+(nd.grid ?? 18)), 6, 48), g1 = g + 1, dx = (x1 - x0) / g, dy = (y1 - y0) / g, le = { ...ev }, fn = ec.c(nd.z_expr as string)[0];
        const gr: (V3 | null)[] = []; let zmn = Infinity, zmx = -Infinity, ok = false;
        for (let iy = 0; iy < g1; iy++) { le.y = y0 + iy * dy; for (let ix = 0; ix < g1; ix++) { le.x = x0 + ix * dx; const z = fn(le); gr.push(nf(z) && ab(z) < 1e6 ? (ok = true, z < zmn && (zmn = z), z > zmx && (zmx = z), [le.x, le.y, z]) : null); } }
        if (ok) {
          const qd: [V3, V3, V3, V3, number][] = [], ct: [V3, V3][] = [];
          for (let iy = 0; iy < g; iy++) for (let ix = 0; ix < g; ix++) { const k = iy * g1 + ix, p0 = gr[k], p1 = gr[k + 1], p2 = gr[k + g1 + 1], p3 = gr[k + g1]; if (p0 && p1 && p2 && p3) qd.push([p0, p1, p2, p3, 0.25 * (p0[2] + p1[2] + p2[2] + p3[2])]); }
          if (nd.project_contours && zmx - zmn > 1e-6) {
            const zf = zmn - 0.12 * (zmx - zmn), eg = (q: [V3, V3, V3, V3, number], vs: number[], i: number): V3 => { const a = q[i] as V3, b = q[(i + 1) & 3] as V3, va = vs[i], vb = vs[(i + 1) & 3], t = ab(vb - va) < 1e-12 ? 0.5 : clampNum(-va / (vb - va), 0, 1); return [a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), zf]; };
            for (let li = 1; li <= 5; li++) for (const q of qd) {
              let cd = 0; const lv = zmn + (zmx - zmn) * (li / 6), vs = [0, 1, 2, 3].map((i) => { const d = (q[i] as V3)[2] - lv; if (d > 0) cd |= 1 << i; return d; }), sA = MS[cd * 2];
              if (sA !== " ") ct.push([eg(q, vs, +sA), eg(q, vs, +MS[cd * 2 + 1])]);
            }
          }
          sl.set(id, [9, qd, ct, zmn, zmx]); box(x0, x1, y0, y1, zmn, zmx);
        }
      } else if (op[0] === "h") {
        const r = evN(nd.r_expr), p = evN(nd.pitch_expr), tr = evN(nd.turns_expr), st = clampNum(rnd(tr * 40), 48, 240), tm = 2 * PI * tr;
        if (nf(r + p + tr) && r > 0 && tr > 0) { const q: V3[] = []; for (let i = 0; i <= st; i++) { const t = (tm * i) / st; q.push([r * cs(t), r * sn(t), (p / (2 * PI)) * t]); } sl.set(id, [10, q]); pts.push(...q); }
      }
    }

    const wb = vp.world_box;
    if (isArr(wb) && wb.length === 6) box(+wb[0], +wb[1], +wb[2], +wb[3], +wb[4], +wb[5]); else if (typeof wb === "number" && wb > 0) box(0, wb, 0, wb, 0, wb);
    if (!pts.length) pts.push([0, 0, 0]);
    const pMin: V3 = [Infinity, Infinity, Infinity], pMax: V3 = [-Infinity, -Infinity, -Infinity];
    for (const p of pts) for (let k = 0; k < 3; k++) { if (p[k] < pMin[k]) pMin[k] = p[k]; if (p[k] > pMax[k]) pMax[k] = p[k]; }
    const sp = mx(1, pMax[0] - pMin[0], pMax[1] - pMin[1], pMax[2] - pMin[2]);
    cam = [qOvr && pM === PM_C ? PM_O : pM, cm ? cm[7] : avg3(pts), qOvr ? qN(qOvr) : defQ(), +(vp.camera?.distance ?? mx(4, 3.2 * sp))];
    let u0 = Infinity, u1 = -Infinity, v0 = Infinity, v1 = -Infinity;
    for (const p of pts) { const [u, v] = pj3(p, cam); if (u < u0) u0 = u; if (u > u1) u1 = u; if (v < v0) v0 = v; if (v > v1) v1 = v; }
    const iW = mx(1, vw - 2 * pad), iH = mx(1, vh - 2 * pad);
    tf = [vw, vh, pad, mn(iW / mx(1e-4, u1 - u0), iH / mx(1e-4, v1 - v0)), 0.5 * (u0 + u1), 0.5 * (v0 + v1)];
  };

  let render = () => {};
  const ch = mkChr(
    container, scene, "spatial3d", opts?.lang, ["3d", "byrne", "export-svg"], ps, ec, ev, () => render(), solve,
    (nodeOv, rstV, full) => {
      if (full) po3.clear();
      if (rstV) { pM = initM; qOvr = null; actP = defP(); }
      if (nodeOv || hasOv) { hasOv = !!nodeOv; wNodes = nodeOv ? nodes.map((n) => (hasOwn(nodeOv, n.id) ? { ...n, ...nodeOv[n.id] } : n)) : nodes; plan = buildDagPlan(wNodes, ec, true); }
    },
    (t) => {
      const vpP = ga(t, "data-view-preset"); if (!vpP) return false;
      if (vpP === "cavalier") { pM = PM_C; qOvr = null; actP = vpP; }
      else if (vpP === "persp") { pM = pM === PM_P ? PM_O : (qOvr ||= defQ(), PM_P); actP = pM === PM_P ? vpP : null; }
      else { pM = PM_O; qOvr = qYP(vpP === "left" ? -90 : 0, vpP === "top" ? 90 : 0); actP = vpP; }
      ch[7](); solve(); render(); return true;
    },
    () => qa("[data-view-preset]", (b) => sa(b, "aria-pressed", ga(b, "data-view-preset") === actP), container),
    (ids) => ids.every((id) => sl.has(id)),
    undefined,
    (c) => { qOvr = qYP(+(c.yaw_deg ?? vp.camera?.yaw_deg ?? 35), +(c.pitch_deg ?? vp.camera?.pitch_deg ?? 25)); if (pM === PM_C) pM = PM_O; actP = pM === PM_P ? "persp" : null; },
    undefined, "\u672a\u5b9a\u4e49",
  );

  if (plan.cy) ch[8]("Cyclic dependency", "risk");
  else {
    const svg = createSvgEl("svg", { class: "ve-svg", "data-engine": "spatial3d", viewBox: "0 0 " + vw + " " + vh, role: "img", "aria-label": scene.title_zh, style: "touch-action:none;user-select:none;background:" + toneVar("bg") }, ch[0]);
    ch[1](svg);
    let dragK: "node" | "arc" | null = null, dragId: string | null = null, mounted = false, arcV0: V3 = [0, 0, 1], qSt: Qt = BQ, lPt: V2 = [0, 0];
    const prevP = new Map<string, PlacedLabel>(), wCache = new Map<string, number>();
    const arcV = (cx: number, cy: number, r: DOMRect): V3 => { const rd = mx(1, 0.5 * mn(r.width, r.height)), x = (cx - r.left - 0.5 * r.width) / rd, y = (r.top + 0.5 * r.height - cy) / rd, d2 = x * x + y * y; return d2 <= 1 ? [x, y, sq(1 - d2)] : [x / sq(d2), y / sq(d2), 0]; };
    const getR = () => { const r = svg.getBoundingClientRect(); return r.width > 0 && r.height > 0 ? r : null; }, toSvg = (e: PointerEvent, r: DOMRect): V2 => [((e.clientX - r.left) / r.width) * vw, ((e.clientY - r.top) / r.height) * vh];
    svg.onpointerdown = (e) => {
      const r = !e.button ? getR() : null; if (!r) return;
      dragId = ga((e.target as Element | null)?.closest?.("[data-drag-node]") ?? null, "data-drag-node");
      dragK = dragId ? "node" : "arc"; qSt = qOvr ? qN(qOvr) : defQ(); arcV0 = arcV(e.clientX, e.clientY, r); lPt = toSvg(e, r);
      try { svg.setPointerCapture(e.pointerId); } catch { /* ignore */ }
    };
    svg.onpointermove = (e) => {
      const r = dragK ? getR() : null; if (!r) return;
      if (dragK === "arc") {
        const v1 = arcV(e.clientX, e.clientY, r), dt = clampNum(dot(arcV0, v1), -1, 1), cr = crs(arcV0, v1);
        qOvr = qN(qM(dt > -0.9999 ? qN([1 + dt, cr[0], cr[1], cr[2]]) : [0, ...un3(crs(arcV0, B3[+(ab(arcV0[0]) >= 0.9)]))], qSt));
        if (pM === PM_C) pM = PM_O; actP = pM === PM_P ? "persp" : null; ch[7](); solve();
      } else {
        const nd = wNodes.find((n) => n.id === dragId), sN = nd && G(nd.id); if (!nd || !sN) return;
        const [px, py] = toSvg(e, r);
        if (nd.op[7] === "o" && sN[2]) {
          const pN = S(nd.t_param ?? ""), sp = ch[14](pN), a2 = px3(sN[2][0], cam, tf), b2 = px3(sN[2][1], cam, tf), dx = b2[0] - a2[0], dy = b2[1] - a2[1], l2 = dx * dx + dy * dy;
          if (!sp || l2 < 1e-6) return;
          let t = ((px - a2[0]) * dx + (py - a2[1]) * dy) / l2;
          if (sp.snap_targets) { const ln = sq(l2); for (const tg of sp.snap_targets) if (ab(t - tg) * ln < 6) { t = tg; break; } }
          ps[pN] = clampNum(t, mx(0, sp.min ?? 0), mn(1, sp.max ?? 1)); solve(); ch[7]();
        } else if (nd.op[7] === "f" && sN[0] === 1) {
          const dx = (px - lPt[0]) / tf[3], dy = (lPt[1] - py) / tf[3]; lPt = [px, py];
          po3.set(nd.id, add(sN[1], cam[0] === PM_C ? [0, dx, dy] : qR(cam[2], [dx, dy, 0], 1))); solve();
        } else return;
      }
      ch[5](); ch[4]();
    };
    svg.onpointerup = svg.onpointercancel = () => { if (dragK) { dragK = null; dragId = null; render(); } };

    render = () => {
      tc(svg, "");
      const [gBg, gBk, gFc, gFr, gAt, gPt, gLb] = "bg back faces front atoms pts labels".split(" ").map((c) => createSvgEl("g", { class: "lk3d-" + c }, svg));
      createSvgEl("rect", { x: 0, y: 0, width: vw, height: vh, fill: toneVar("surface"), rx: 8 }, gBg);
      const segs: Segment2D[] = [], lbls: LabelAnchorInput[] = [], unfolded = new Set<string>(), tris: FT[] = [], dC = mx(1e-3, cam[3]), pr = cam[0] === PM_P, hlrC = new Map<string, [boolean[], boolean[], V3[]]>();
      const vNds: [GeomNodeBase, SN][] = [];
      for (const idx of plan.to) { const n = wNodes[idx], s = sl.get(n.id); if (s && !n.hidden && !ch[9](n.id)) { vNds.push([n, s]); if (s[0] === 6) unfolded.add(S(n.mesh || "")); } }
      for (const [n, s] of vNds) {
        const m = s[0] === 0 ? (s[1] as M3) : null;
        if (m && !unfolded.has(n.id) && m[0].length) {
          const [fF, eV] = clsHLR(m, cam), pj = m[0].map((v) => pj3(v, cam));
          hlrC.set(n.id, [fF, eV, pj]);
          if (m[8]) m[4].forEach((f, fi) => {
            if (!fF[fi] || f.length < 3) return;
            const [u0, v0, d0] = pj[f[0]], iw0 = invW(d0, dC, pr);
            for (let k = 1; k < f.length - 1; k++) { const [u1, v1, d1] = pj[f[k]], [u2, v2, d2] = pj[f[k + 1]], a2 = c2d(u1 - u0, v1 - v0, u2 - u0, v2 - v0); if (ab(a2) >= 1e-12) tris.push([[u0, v0], [u1, v1], [u2, v2], d0, d1, d2, iw0, invW(d1, dC, pr), invW(d2, dC, pr), a2]); }
          });
        }
      }
      const dark = isDarkTheme(), mCol = toneVar("muted"), bbCol = toneVar("border-bright"), sfCol = toneVar("surface"), P3 = (p: V3) => px3(p, cam, tf);
      const addSeg = (a: V2 | V3, b: V2 | V3) => segs.push({ x1: a[0], y1: a[1], x2: b[0], y2: b[1] });
      const ln = (g: Element, a: V2 | V3, b: V2 | V3, c: string, w: number, d = false, sg = false) => { if (sg) addSeg(a, b); return svgLn(g, a[0], a[1], b[0], b[1], c, w, d); };
      const hlrLn = (va: V3, vb: V3, col: string, sw: number, fD: boolean, mul: number, rf?: (e: Element) => Element) => { for (const [u0, u1, vis] of splitHLR(va, vb, cam, tris)) { const v = vis && !fD, el = ln(v ? gFr : gBk, px2(tf, u0), px2(tf, u1), col, v ? sw : mx(1.4, sw * mul), !v, true); rf?.(el); } };
      const ptsS = (pts: (V2 | V3)[]) => pts.map((p) => P(p[0], p[1])).join(" ");
      const polyEl = (g: Element, pts: (V2 | V3)[], fill: string, fo: number, st = "none", sw = 0) => createSvgEl("polygon", { points: ptsS(pts), fill, "fill-opacity": fo, stroke: st, "stroke-width": f1(sw), "stroke-linejoin": "round" }, g);
      const polyD = (pts: (V2 | V3)[]) => pts.map((p, i) => (i ? "L" : "M") + P(p[0], p[1])).join("");
      const arrow = (g: Element, a: V3, b: V3, fill: string, sz: number) => { const dx = b[0] - a[0], dy = b[1] - a[1], l = hy(dx, dy); if (l >= 2) { const ux = dx / l, uy = dy / l, bx = b[0] - sz * ux, by = b[1] - sz * uy; polyEl(g, [[b[0], b[1]], [bx - 0.45 * sz * uy, by + 0.45 * sz * ux], [bx + 0.45 * sz * uy, by - 0.45 * sz * ux]], fill, 1); } };
      const splitRing = (pts: V3[], col: string, sw: number, swB: number, cut: number) => {
        let fS: V2[] = [], bS: V2[] = [];
        const fl = (p: V2[], bk: boolean) => p.length >= 2 && svgPath(bk ? gBk : gFr, polyD(p), bk ? mCol : col, bk ? swB : sw, "none", 0, bk);
        for (const [px, py, pz] of pts) if (pz >= cut - 1e-5) { fl(bS, true); bS = []; fS.push([px, py]); } else { fl(fS, false); fS = []; bS.push([px, py]); }
        fl(bS, true); fl(fS, false);
      };
      const mkRing = (c: V3, r: number, u: V3, v: V3): V3[] => { const o: V3[] = []; for (let j = 0; j <= 48; j++) { const th = (2 * PI * j) / 48; o.push(P3(add(add(c, u, r * cs(th)), v, r * sn(th)))); } return o; };

      if (vp.show_grid || vp.show_axes) {
        const spR = mx(1, ((vw - 2 * pad) / tf[3]) * 0.35);
        if (vp.show_grid) {
          const st = mx(1, rnd(spR / 3)); let d = "";
          for (let k = -3; k <= 3; k++) { const kv = k * st; d += polyD([P3([-3 * st, kv, 0]), P3([3 * st, kv, 0])]) + polyD([P3([kv, -3 * st, 0]), P3([kv, 3 * st, 0])]); }
          svgPath(gBg, d, toneVar("border"), 1);
        }
        if (vp.show_axes) {
          const o = P3([0, 0, 0]), al = mx(1.2, spR * 0.8);
          for (let k = 0; k < 3; k++) {
            const v: V3 = [0, 0, 0]; v[k] = al; const ep = P3(v), lb = "xyz"[k]; ln(gBg, o, ep, bbCol, 1.2); arrow(gBg, o, ep, bbCol, 6);
            lbls.push({ id: "ax_" + lb, text: lb, ax: ep[0], ay: ep[1], nx: ep[0] - o[0], ny: ep[1] - o[1] });
          }
        }
      }

      for (const [n, s] of vNds) {
        const op = s[0], col = toneVar(n.tone), sw = +(n.stroke_w ?? 2), fa = +(n.fill_alpha ?? 0);
        const rf = <T extends Element>(el: T): T => { if (n.byrne_ref) sa(el, "data-ref", S(n.byrne_ref)); return el; };
        if (op === 0) {
          const m = s[1] as M3, hc = hlrC.get(n.id);
          if (hc) {
            const [fF, eV, pj] = hc, ppts: V3[] = pj.map((q) => [...px2(tf, q), q[2]]);
            if (m[8]) m[4].forEach((f, fi) => { if (fF[fi]) rf(polyEl(gFc, f.map((vi) => ppts[vi]), col, fa || 0.06)); });
            m[3].forEach(([i0, i1], ei) => { const v = eV[ei] || !s[3]; rf(ln(v ? gFr : gBk, ppts[i0], ppts[i1], v ? col : mCol, v ? sw : mx(1.3, sw * 0.78), !v, true)); });
            if (s[2] && !m[5].length) {
              const [cx, cy] = P3(m[7]);
              ppts.forEach(([px, py], vi) => { svgCirc(gPt, px, py, 2.6, col, "none", 0, 1); lbls.push({ id: n.id + "_" + m[1][vi], text: m[2][vi], ax: px, ay: py, nx: px - cx, ny: py - cy }); });
            }
          }
          if (m[5].length) {
            const it: [number, () => void][] = [], aP = m[5].map((a) => P3(a[0]));
            for (const [i0, i1] of m[6]) { const p0 = aP[i0], p1 = aP[i1]; it.push([0.5 * (p0[2] + p1[2]) - 1e-4, () => ln(gAt, p0, p1, bbCol, 2.2)]); }
            m[5].forEach((at, ai) => {
              const [px, py, pz] = aP[ai], rx = clampNum(at[1] * tf[3], 4.5, 22), ac_ = toneVar(at[2] || "info");
              it.push([pz, () => { svgCirc(gAt, px, py, rx, ac_, sfCol, 1.3, 1); svgCirc(gAt, px - 0.28 * rx, py - 0.28 * rx, mx(1.2, 0.24 * rx), sfCol, "none", 0, 0.45); }]);
              if (at[3] && m[5].length <= 9) lbls.push({ id: n.id + "_at" + ai, text: at[3], ax: px, ay: py, nx: 0, ny: -1 });
            });
            it.sort((a, b) => a[0] - b[0]).forEach((x) => x[1]());
          }
        } else if (op === 2 || op === 3) {
          hlrLn(s[1], s[2], col, sw, !!n.dashed, 0.82, rf);
          if (op === 3) arrow(gFr, P3(s[1]), P3(s[2]), col, 9);
        } else if (op === 4 || op === 5) {
          const p3: V3[] = op === 4 ? s[1][0] : s[1], ppts = p3.map(P3);
          rf(polyEl(gFc, ppts, col, fa || (op === 4 ? 0.22 : 0.16)));
          p3.forEach((va, i) => {
            const nx = (i + 1) % p3.length;
            if (s[2] && tris.length) hlrLn(va, p3[nx], col, sw, false, 0.85, rf);
            else rf(ln(gFr, ppts[i], ppts[nx], col, sw, false, true));
          });
        } else if (op === 6) {
          const [f3, h, g3] = s[1] as [V3[][], [V3, V3][], V3[], number];
          f3.map((fl) => { const pxs = fl.map(P3); return [avg3(pxs)[2], pxs] as const; }).sort((a, b) => a[0] - b[0]).forEach(([, p2s]) => { rf(polyEl(gFc, p2s, col, fa || 0.1, col, sw)); p2s.forEach((a, k) => addSeg(a, p2s[(k + 1) % p2s.length])); });
          h.forEach(([h0, h1]) => ln(gFr, P3(h0), P3(h1), toneVar("info"), 1.8, true));
          if (g3.length >= 2) rf(svgPath(gFr, polyD(g3.map(P3)), toneVar("accent"), 2.6));
        } else if (op === 7) {
          const p = s[1] as V3, r = s[2] as number, rg = s[3] as number, cP = P3(p), rP = r * tf[3] * (pr ? dC * invW(cP[2], dC, true) : 1);
          rf(svgCirc(gFr, cP[0], cP[1], rP, col, col, sw, fa || 0.06));
          for (let k = 0; k < rg; k++) splitRing(mkRing(p, r, B3[k], B3[(k + 1) % 3]), col, 1.2, 1.2, cP[2]);
        } else if (op === 8) {
          const bc = s[1] as V3, r = s[2] as number, hh = s[3] as number, ck = s[4] as string, rT = ck === "cone" ? 0 : ck === "frustum" ? 0.5 * r : r, topC: V3 = [bc[0], bc[1], bc[2] + hh], bC = P3(bc), tC = P3(topC);
          const bR = mkRing(bc, r, B3[0], B3[1]), tR = mkRing(topC, rT, B3[0], B3[1]);
          const dx = tC[0] - bC[0], dy = tC[1] - bC[1], axN = hy(dx, dy) > 1e-6, ny0 = axN ? -dy : 1, nx0 = axN ? dx : 0;
          let bPos: [V3, V3] | null = null, bNeg: [V3, V3] | null = null, mxS = -Infinity, mnS = Infinity;
          bR.forEach((bp, k) => { const scV = (bp[0] - bC[0]) * ny0 + (bp[1] - bC[1]) * nx0; if (scV > mxS) { mxS = scV; bPos = [bp, tR[k]]; } if (scV < mnS) { mnS = scV; bNeg = [bp, tR[k]]; } });
          if (r > 1e-6) splitRing(bR, col, sw, sw * 0.85, bC[2]);
          if (rT > 1e-6) rf(svgPath(gFr, polyD(tR), col, sw));
          for (const p of [bPos, bNeg]) if (p) rf(ln(gFr, p[0], p[1], col, sw));
        } else if (op === 9) {
          const [, qd, ct, zmn, zmx] = s, dz = mx(1e-6, zmx - zmn), [cr, cg, cb, dr, dg, db] = dark ? [108, 176, 232, 116, -45, -153] : [44, 106, 158, 124, -31, -134], gS = rf(createSvgEl("g", { "fill-opacity": 0.72, stroke: toneVar("border"), "stroke-width": 0.6 }, gFc));
          (qd as [V3, V3, V3, V3, number][]).map(([p0, p1, p2, p3, zm]) => { const ps_ = [p0, p1, p2, p3].map(P3), u = clampNum((zm - zmn) / dz, 0, 1); return [avg3(ps_)[2], ptsS(ps_), "rgb(" + rnd(cr + u * dr) + "," + rnd(cg + u * dg) + "," + rnd(cb + u * db) + ")"] as const; }).sort((a, b) => a[0] - b[0]).forEach(([, pts, fill]) => createSvgEl("polygon", { points: pts, fill }, gS));
          (ct as [V3, V3][]).forEach(([a, b]) => ln(gBk, P3(a), P3(b), mCol, 1.1));
        } else if (op === 10) {
          rf(svgPath(gFr, polyD((s[1] as V3[]).map(P3)), col, sw));
        } else if (op === 1) {
          const [px, py] = P3(s[1]), dg = !!n.draggable, pC = toneVar(n.tone ?? (dg ? "accent" : "ink"));
          if (dg) {
            svgCirc(gPt, px, py, 8, pC, pC, 1, 0.14); rf(svgCirc(gPt, px, py, 4.5, sfCol, pC, 2.2, 1));
            const hit = svgCirc(gPt, px, py, 22, "transparent", "none", 0, 0); sa(hit, "data-drag-node", n.id); hit.style.cursor = "grab";
          } else rf(svgCirc(gPt, px, py, 4.2, pC, sfCol, 1.5, 1));
          if (n.label) lbls.push({ id: "pt_" + n.id, text: n.label, ax: px, ay: py, nx: 0, ny: -1 });
        }
      }
      mounted = drawPlacedLabels(svg, gLb, lbls, segs, vw, vh, !!dragK, true, prevP, wCache, mounted);
      ch[10](); ch[11]();
    };

    solve(); render(); ch[12]();
  }
  return { destroy: ch[15], setParams: (v) => !plan.cy && ch[13](undefined, v), getState: () => ({ ...ps }) };
}

autoBootGeom("spatial3d", mountSpatial3D);
const LucernSpatial3D = { mount: mountSpatial3D };
export default LucernSpatial3D;
