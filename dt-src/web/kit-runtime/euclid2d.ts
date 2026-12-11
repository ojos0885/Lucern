import {
  ab, at2, autoBootGeom, clampNum, clipSegmentToRect, createSvgEl, cs, doc, f1, footPt, ga, getCirc, getPt, hy, isArr, lp, mn, mountGeom2D,
  mx, nf, P, PI, populateEnvFromParams, qa, qs, radPts, renderBasicShapeNode, renderGridAndAxes, renderMarksSvg,
  rnd, sa, setRef, sn, solveSingleNode, sq, svgCirc, svgLn, svgPath, tc, toneVar, W, worldToPx, pxToWorld,
  type ChrT, type Geom2DHandle, type GeomNodeBase, type LucernGeomSceneV1, type MountOptions, type Point2D,
  type SNV, type SolveCtx, type VT,
} from "./core";

export type Euclid2DInstance = Geom2DHandle;
const SPECIAL_DEGS = [0, 30, 45, 60, 90, 120, 135, 150, 180, 210, 225, 240, 270, 300, 315, 330];
const pt = (x: number, y: number): Point2D => ({ x, y });

type SbTool = "select" | "segment" | "perp" | "parallel" | "measure";
type SbItem =
  | { k: "seg"; a: Point2D; b: Point2D }
  | { k: "perp"; p: Point2D; a: Point2D; b: Point2D; h: Point2D }
  | { k: "par"; p: Point2D; a: Point2D; b: Point2D }
  | { k: "md"; a: Point2D; b: Point2D }
  | { k: "ma"; a: Point2D; v: Point2D; c: Point2D };

function solveEuclidExtra(node: GeomNodeBase, ctx: SolveCtx, depth: number): Point2D | SNV | null {
  const { sl, ps, ev, ec } = ctx, op = node.op, P = (id: unknown) => getPt(sl, id), C = (id: unknown) => getCirc(sl, id);
  const a = P(node.a), b = P(node.b), c = P(node.c);

  if (op === "point_on_line" || op === "point_on_segment" || op === "point_ratio") {
    const r = op === "point_ratio" ? ec.e(node.ratio_expr as string, ev) : +ev[String(node.t_param ?? "")];
    const t = op === "point_on_segment" ? clampNum(nf(r) ? r : 0.5, 0, 1) : op === "point_on_line" && !nf(r) ? 0.5 : r;
    return a && b && nf(t) ? lp(a, b, t) : null;
  }
  if (op === "centroid") return a && b && c ? pt((a.x + b.x + c.x) / 3, (a.y + b.y + c.y) / 3) : null;
  if (op === "point_on_circle") {
    const cr = C(node.circle), rad = node.angle_deg_param ? (+ev[String(node.angle_deg_param)] * PI) / 180 : +ev[String(node.angle_param ?? "")];
    return cr && nf(rad) ? pt(cr.cx + cr.r * cs(rad), cr.cy + cr.r * sn(rad)) : null;
  }
  if (op === "circumcenter" || op === "incenter" || op === "orthocenter") {
    if (!a || !b || !c) return null;
    if (op === "incenter") { const la = hy(b.x - c.x, b.y - c.y), lb = hy(c.x - a.x, c.y - a.y), lc = hy(a.x - b.x, a.y - b.y), s = la + lb + lc; return s < 1e-12 ? null : pt((la * a.x + lb * b.x + lc * c.x) / s, (la * a.y + lb * b.y + lc * c.y) / s); }
    const y1 = b.y - c.y, y2 = c.y - a.y, y3 = a.y - b.y, d = 2 * (a.x * y1 + b.x * y2 + c.x * y3); if (ab(d) < 1e-12) return null;
    const a2 = a.x ** 2 + a.y ** 2, b2 = b.x ** 2 + b.y ** 2, c2 = c.x ** 2 + c.y ** 2;
    const cx = (a2 * y1 + b2 * y2 + c2 * y3) / d, cy = (a2 * (c.x - b.x) + b2 * (a.x - c.x) + c2 * (b.x - a.x)) / d;
    return op === "circumcenter" ? pt(cx, cy) : pt(a.x + b.x + c.x - 2 * cx, a.y + b.y + c.y - 2 * cy);
  }
  if (op === "tangent_points") {
    const c1 = C(node.circle), f = P(node.from);
    if (!c1 || !f) return null;
    const dx = f.x - c1.cx, dy = f.y - c1.cy, d = hy(dx, dy);
    if (!nf(d) || d < c1.r - 1e-12) return null;
    const de = mx(d, c1.r), [p0, p1] = radPts(c1, dx, dy, de, (c1.r * c1.r) / de), br = node.branch;
    return br === 0 || br === 1 ? (br ? p1 : p0) : (br === "lower") === (p0.y <= p1.y) ? p0 : p1;
  }
  if (op === "locus" && depth === 0) {
    const drv = String(node.driver_param ?? ""), sp = ctx.sc.params.find((p) => p.name === drv), nS = mn(240, mx(8, rnd(+(node.samples ?? 64)))), pts: Point2D[] = [];
    if (sp && typeof sp.min === "number" && typeof sp.max === "number") {
      const sSt = { ...ps }, sEnv: Record<string, number> = {}, sSlv = new Map<string, SNV>(), sCtx: SolveCtx = { ...ctx, ps: sSt, ev: sEnv, sl: sSlv, bm: new Map() };
      for (let s = 0; s <= nS; s++) {
        sSt[drv] = sp.min + ((sp.max - sp.min) * s) / nS; populateEnvFromParams(ctx.sc.params, sSt, sEnv);
        for (const idx of ctx.pl.to) { const nd = ctx.nd[idx]; if (nd.id === node.id) break; sSlv.set(nd.id, solveSingleNode(nd, sCtx, 1)); }
        const p = getPt(sSlv, node.point); if (p) pts.push(p);
      }
    }
    return { k: 4, ok: pts.length >= 2, q: pts };
  }
  return { k: 2, ok: true };
}

function mountEuclid2D(container: HTMLElement, scene: LucernGeomSceneV1, opts?: MountOptions): Euclid2DInstance {
  const snap = (v: number, t: readonly number[] | undefined, s: number) => { if (t) for (const tg of t) if (ab(v - tg) * s < 6) return tg; return v; };
  const hasSb = !!(scene.sandbox_tools && scene.sandbox_tools.length);
  let tool: SbTool = "select", picks: Point2D[] = [], segPick: [Point2D, Point2D] | null = null, lastMd = false;
  const items: SbItem[] = [];
  let sbCh: ChrT | null = null, sbVt: VT | null = null, sbSl: ReadonlyMap<string, SNV> | null = null, sbSvg: SVGSVGElement | null = null;

  const syncSb = () => {
    if (!sbCh) return;
    qa('[data-sandbox-bar="1"] button[data-tool]', (b) => {
      const t = ga(b, "data-tool");
      if (t === "undo" || t === "clear") (b as HTMLButtonElement).disabled = !items.length && !picks.length && !segPick;
      else sa(b, "aria-pressed", t === tool);
    }, container);
  };
  const clearPicks = () => { picks = []; segPick = null; lastMd = false; };
  const drawPill = (g: Element, x: number, y: number, txt: string, kind: string) => {
    const pg = createSvgEl("g", { class: "lk-sb-pill", "data-sb-measure": kind }, g), w = txt.length * 7.2 + 12;
    createSvgEl("rect", { x: f1(x - w * 0.5), y: f1(y - 10), width: f1(w), height: 20, rx: 5, fill: toneVar("surface"), stroke: toneVar("border-bright"), "stroke-width": 1 }, pg);
    createSvgEl("text", { x: f1(x), y: f1(y), "text-anchor": "middle", "dominant-baseline": "central", "font-size": 12, fill: toneVar("text"), class: "lk-halo t" }, pg, false, txt);
  };
  const drawSbLayer = (svg: SVGSVGElement, vt: VT, sl: ReadonlyMap<string, SNV>) => {
    sbVt = vt; sbSl = sl;
    if (!hasSb) return;
    if (tool === "select") clearPicks();
    const g = createSvgEl("g", { class: "lk-sb-layer" }, svg), wp = (p: Point2D) => worldToPx(vt, p.x, p.y), cA = toneVar("accent"), cI = toneVar("info"), cW = toneVar("warn");
    for (const it of items) {
      if (it.k === "seg") {
        const [x1, y1] = wp(it.a), [x2, y2] = wp(it.b);
        svgLn(g, x1, y1, x2, y2, cA, 1.8, true); svgCirc(g, x1, y1, 3, cA, "none", 0, 1); svgCirc(g, x2, y2, 3, cA, "none", 0, 1);
      } else if (it.k === "perp") {
        const [px, py] = wp(it.p), [hx, hy_] = wp(it.h), [ax, ay] = wp(it.a), [bx, by] = wp(it.b), tx = bx - ax, ty = by - ay, l2 = hy(tx, ty), dx1 = px - hx, dy1 = py - hy_, l1 = hy(dx1, dy1);
        svgLn(g, px, py, hx, hy_, cI, 1.8, true);
        if (l2 > 1e-3) {
          const t = ((hx - ax) * tx + (hy_ - ay) * ty) / (l2 * l2);
          if (t < 0 || t > 1) svgLn(g, t < 0 ? ax : bx, t < 0 ? ay : by, hx, hy_, toneVar("muted"), 1.2, true);
          if (l1 > 1e-3) {
            const s = 9, ux = (dx1 / l1) * s, uy = (dy1 / l1) * s, dirX = tx / l2, dirY = ty / l2;
            const sgn = ((0.5 * (ax + bx) - hx) * dirX + (0.5 * (ay + by) - hy_) * dirY) >= 0 ? 1 : -1;
            const vx = dirX * s * sgn, vy = dirY * s * sgn;
            svgPath(g, "M" + P(hx + ux, hy_ + uy) + "L" + P(hx + ux + vx, hy_ + uy + vy) + "L" + P(hx + vx, hy_ + vy), cI, 1.4);
          }
        }
        svgCirc(g, px, py, 3, cI, toneVar("surface"), 1, 1);
        svgCirc(g, hx, hy_, 3, cI, toneVar("surface"), 1, 1);
      } else if (it.k === "par") {
        const dx = it.b.x - it.a.x, dy = it.b.y - it.a.y, l = hy(dx, dy);
        if (l > 1e-9) {
          const k = (hy(vt.x1 - vt.x0, vt.y1 - vt.y0) * 2) / l, cl = clipSegmentToRect(it.p.x - dx * k, it.p.y - dy * k, it.p.x + dx * k, it.p.y + dy * k, vt.x0, vt.y0, vt.x1, vt.y1);
          if (cl) { const [x1, y1] = worldToPx(vt, cl[0], cl[1]), [x2, y2] = worldToPx(vt, cl[2], cl[3]); svgLn(g, x1, y1, x2, y2, toneVar("ok"), 1.8, true); }
        }
      } else if (it.k === "md") {
        const [x1, y1] = wp(it.a), [x2, y2] = wp(it.b), d = hy(it.b.x - it.a.x, it.b.y - it.a.y);
        svgLn(g, x1, y1, x2, y2, cW, 1.6, true);
        drawPill(g, 0.5 * (x1 + x2), 0.5 * (y1 + y2) - 12, "d = " + d.toFixed(2), "dist");
      } else if (it.k === "ma") {
        const [ax, ay] = wp(it.a), [vx, vy] = wp(it.v), [cx, cy] = wp(it.c);
        svgLn(g, vx, vy, ax, ay, cW, 1.4, true); svgLn(g, vx, vy, cx, cy, cW, 1.4, true);
        const ux1 = it.a.x - it.v.x, uy1 = it.a.y - it.v.y, ux2 = it.c.x - it.v.x, uy2 = it.c.y - it.v.y, den = hy(ux1, uy1) * hy(ux2, uy2);
        if (den > 1e-9) {
          const deg = (Math.acos(clampNum((ux1 * ux2 + uy1 * uy2) / den, -1, 1)) * 180) / PI;
          const a1 = at2(ay - vy, ax - vx), a2 = at2(cy - vy, cx - vx), df = ((a2 - a1 + 3 * PI) % (PI * 2)) - PI, r = 16;
          svgPath(g, "M" + P(vx + r * cs(a1), vy + r * sn(a1)) + "A" + P(r, r) + " 0 0 " + +(df >= 0) + " " + P(vx + r * cs(a2), vy + r * sn(a2)), cW, 1.4);
          const am = a1 + df * 0.5;
          drawPill(g, vx + 30 * cs(am), vy + 30 * sn(am), "\u2220 = " + deg.toFixed(1) + "\u00b0", "angle");
        }
      }
    }
    if (tool !== "select" && !lastMd) for (const pk of picks) { const [px, py] = wp(pk); svgCirc(g, px, py, 5, "none", cA, 1.6, 0); }
    syncSb();
  };

  const snapOrPick = (px: number, py: number, vt: VT, sl: ReadonlyMap<string, SNV>): { p: Point2D; snapped: boolean } => {
    let bestD = 18.01, bestP: Point2D | null = null;
    const chk = (p: Point2D) => { const [qx, qy] = worldToPx(vt, p.x, p.y), d = hy(qx - px, qy - py); if (d < bestD) { bestD = d; bestP = p; } };
    for (const nd of scene.nodes) { if (!nd.hidden && !sbCh?.[9](nd.id)) { const p = getPt(sl, nd.id); if (p) chk(p); } }
    for (const it of items) {
      if (it.k === "seg" || it.k === "md") { chk(it.a); chk(it.b); }
      else if (it.k === "perp") chk(it.h);
      else if (it.k === "ma") { chk(it.a); chk(it.v); chk(it.c); }
    }
    if (bestP) return { p: bestP, snapped: true };
    const [wx, wy] = pxToWorld(vt, px, py);
    return { p: pt(wx, wy), snapped: false };
  };
  const hitSeg = (px: number, py: number, vt: VT, sl: ReadonlyMap<string, SNV>): [Point2D, Point2D] | null => {
    let bestD = 12.01, bestS: [Point2D, Point2D] | null = null;
    const chkSeg = (a: Point2D, b: Point2D) => {
      const [x1, y1] = worldToPx(vt, a.x, a.y), [x2, y2] = worldToPx(vt, b.x, b.y);
      const vx = x2 - x1, vy = y2 - y1, l2 = vx * vx + vy * vy;
      const t = l2 < 1e-9 ? 0 : clampNum(((px - x1) * vx + (py - y1) * vy) / l2, 0, 1);
      const d = hy(px - (x1 + t * vx), py - (y1 + t * vy));
      if (d < bestD) { bestD = d; bestS = [a, b]; }
    };
    for (const nd of scene.nodes) {
      if (nd.hidden || sbCh?.[9](nd.id)) continue;
      if (nd.op === "segment" || nd.op === "line" || nd.op === "ray") { const a = getPt(sl, nd.a), b = getPt(sl, nd.b); if (a && b) chkSeg(a, b); }
      else if (nd.op === "polygon" && isArr(nd.pts)) {
        const ps_ = nd.pts.map((id) => getPt(sl, id)).filter(Boolean) as Point2D[];
        for (let i = 0; i < ps_.length; i++) chkSeg(ps_[i], ps_[(i + 1) % ps_.length]);
      }
    }
    return bestS;
  };
  const rerenderSb = () => {
    if (!sbSvg || !sbVt || !sbSl) return;
    sbSvg.querySelector(".lk-sb-layer")?.remove();
    drawSbLayer(sbSvg, sbVt, sbSl);
    sbCh?.[3]();
  };

  return mountGeom2D(container, scene, opts, "euclid2d", true, (svg, segs, lbls, _gP, ctx, vt, nds, hid) => {
      renderGridAndAxes(svg, vt, !!scene.viewport.show_grid, !!scene.viewport.show_axes, false, undefined, lbls, segs);
      const gS = createSvgEl("g"), gM = createSvgEl("g"), sl = ctx.sl;
      for (const nd of nds) {
        if (nd.hidden || hid(nd.id)) continue;
        const col = toneVar(nd.tone), sw = nd.stroke_w ?? 1.8;
        if (renderBasicShapeNode(gS, nd, vt, sl, segs, col, sw)) continue;
        if (nd.op === "arc" || nd.op === "sector") {
          const isSec = nd.op === "sector", ctr = getPt(sl, nd.center), pa = getPt(sl, nd.a), pb = getPt(sl, nd.b);
          if (!ctr || !pa || !pb) continue;
          const rPx = hy(pa.x - ctr.x, pa.y - ctr.y) * vt.sx; if (rPx < 1) continue;
          const [cx, cy] = worldToPx(vt, ctr.x, ctr.y), [ax, ay] = worldToPx(vt, pa.x, pa.y), a0 = at2(pa.y - ctr.y, pa.x - ctr.x), a1 = at2(pb.y - ctr.y, pb.x - ctr.x), ccw = nd.ccw !== false, tau = PI * 2;
          const dA = (((ccw ? a1 - a0 : a0 - a1) % tau) + tau) % tau;
          const arc = "A" + P(rPx, rPx) + " 0 " + +(dA > PI) + " " + +!ccw + " " + P(cx + rPx * cs(a1), cy - rPx * sn(a1));
          const fa = isSec ? (nd.fill_alpha ?? 0.16) : 0;
          setRef(svgPath(gS, (isSec ? "M" + P(cx, cy) + "L" : "M") + P(ax, ay) + arc + (isSec ? "Z" : ""), col, sw, fa > 0 ? col : "none", fa, !!nd.dashed), nd);
        } else if (nd.op === "locus") {
          const sv = sl.get(nd.id);
          if (sv?.ok && sv.q && sv.q.length >= 2) setRef(svgPath(gS, sv.q.map((p, k) => (k ? "L" : "M") + P(...worldToPx(vt, p.x, p.y))).join(""), col, sw, "none", 0, true), nd);
        }
      }
      renderMarksSvg(gM, scene, vt, sl, ctx.ev, ctx.ec, lbls, hid);
      for (const mk of scene.marks ?? []) {
        if (hid("", mk.id) || (mk.kind !== "tick" && mk.kind !== "parallel_arrow")) continue;
        const a = W(vt, sl, mk.a), b = W(vt, sl, mk.b); if (!a || !b) continue;
        const [ax, ay] = a, [bx, by] = b, len = hy(bx - ax, by - ay); if (len < 12) continue;
        const mC = toneVar(mk.tone ?? "muted"), ux = (bx - ax) / len, uy = (by - ay) / len, nx = -uy, ny = ux, cnt = mk.count ?? 1;
        for (let k = 0; k < cnt; k++) {
          const off = (k - (cnt - 1) * 0.5) * 5, cx = 0.5 * (ax + bx) + ux * off, cy = 0.5 * (ay + by) + uy * off;
          if (mk.kind === "tick") svgLn(gM, cx - nx * 4.5, cy - ny * 4.5, cx + nx * 4.5, cy + ny * 4.5, mC, 1.5);
          else svgPath(gM, "M" + P(cx - ux * 4 + nx * 4, cy - uy * 4 + ny * 4) + "L" + P(cx + ux * 2, cy + uy * 2) + "L" + P(cx - ux * 4 - nx * 4, cy - uy * 4 - ny * 4), mC, 1.4);
        }
      }
      svg.append(gS, gM);
    }, solveEuclidExtra, (nd, wx, wy, vt, sl, fP, updP) => {
      const isS = nd.op === "point_on_segment";
      if (nd.op === "point_on_line" || isS) {
        const a = getPt(sl, nd.a), bP = getPt(sl, nd.b), pN = String(nd.t_param ?? ""), sp = fP(pN);
        if (a && bP && sp) { const dx = bP.x - a.x, dy = bP.y - a.y, l2 = dx * dx + dy * dy; if (l2 > 1e-12) updP(pN, clampNum(snap(((wx - a.x) * dx + (wy - a.y) * dy) / l2, sp.snap_targets, sq(l2) * vt.sx), isS ? mx(0, sp.min ?? 0) : (sp.min ?? -2), isS ? mn(1, sp.max ?? 1) : (sp.max ?? 2))); }
      } else if (nd.op === "point_on_circle") {
        const c = getCirc(sl, nd.circle), isDeg = !!nd.angle_deg_param, pN = String(isDeg ? nd.angle_deg_param : nd.angle_param ?? ""), sp = fP(pN);
        if (c && sp) {
          let deg = (at2(wy - c.cy, wx - c.cx) * 180) / PI; if (deg < 0) deg += 360; if ((sp.min ?? 0) < 0 && deg > 180) deg -= 360;
          deg = snap(deg, SPECIAL_DEGS, ((c.r * PI) / 180) * vt.sx);
          updP(pN, clampNum(isDeg ? deg : (deg * PI) / 180, sp.min ?? -360, sp.max ?? 360));
        }
      }
    }, undefined, {
      caps: hasSb ? ["2d", "byrne", "export-svg", "sandbox"] : ["2d", "byrne", "export-svg"],
      canDrag: () => !hasSb || tool === "select",
      onInit: (_st, _vt, ch, svg) => {
        sbCh = ch; sbSvg = svg;
        if (!hasSb) return;
        if (!qs('[data-sandbox-bar="1"]', container) && doc) {
          const bar = doc.createElement("div"); bar.className = "ctrl-bar"; sa(bar, "data-sandbox-bar", "1");
          for (const k of "select,segment,perp,parallel,measure,undo,clear".split(",")) {
            const b = doc.createElement("button"); b.type = "button"; b.className = "lk-pill"; sa(b, "data-tool", k); b.style.cssText = "min-width:44px;min-height:44px"; tc(b, k[0].toUpperCase() + k.slice(1)); bar.appendChild(b);
          }
          container.appendChild(bar);
        }
        syncSb();
        svg.addEventListener("pointerdown", (e) => {
          if (tool === "select" || e.button || !sbVt || !sbSl) return;
          const r = svg.getBoundingClientRect(); if (r.width <= 0 || r.height <= 0) return;
          const px = ((e.clientX - r.left) / r.width) * sbVt.w, py = ((e.clientY - r.top) / r.height) * sbVt.h;
          const pk = snapOrPick(px, py, sbVt, sbSl), seg = !pk.snapped ? hitSeg(px, py, sbVt, sbSl) : null;
          if (tool === "segment") {
            picks.push(pk.p);
            if (picks.length === 2) { items.push({ k: "seg", a: picks[0], b: picks[1] }); clearPicks(); }
          } else if (tool === "perp" || tool === "parallel") {
            const pushPP = (p: Point2D, a: Point2D, b: Point2D) => {
              if (tool === "perp") { const h = footPt(p, a, b); if (h) items.push({ k: "perp", p, a, b, h }); }
              else items.push({ k: "par", p, a, b });
              clearPicks();
            };
            if (seg && picks.length === 1) pushPP(picks[0], seg[0], seg[1]);
            else if (seg && !picks.length) segPick = seg;
            else if (segPick) pushPP(pk.p, segPick[0], segPick[1]);
            else { picks.push(pk.p); if (picks.length === 3) pushPP(picks[0], picks[1], picks[2]); }
          } else if (tool === "measure") {
            if (lastMd && items.length && items[items.length - 1].k === "md" && picks.length === 2) {
              const prev = items[items.length - 1] as { k: "md"; a: Point2D; b: Point2D };
              items[items.length - 1] = { k: "ma", a: prev.a, v: prev.b, c: pk.p }; clearPicks();
            } else if (seg && !picks.length) {
              items.push({ k: "md", a: seg[0], b: seg[1] }); clearPicks();
            } else {
              picks.push(pk.p);
              if (picks.length === 2) { items.push({ k: "md", a: picks[0], b: picks[1] }); lastMd = true; }
            }
          }
          rerenderSb();
        });
      },
      onBtn: (btn) => {
        if (!hasSb) return false;
        if (ga(btn, "data-go") === "reset") { clearPicks(); return false; }
        const t = ga(btn, "data-tool"); if (!t) return false;
        if (t === "undo") { if ((picks.length && !lastMd) || segPick) clearPicks(); else { clearPicks(); items.pop(); } }
        else if (t === "clear") { items.length = 0; clearPicks(); }
        else { tool = t as SbTool; clearPicks(); }
        rerenderSb(); return true;
      },
      onRender: (svg, vt, sl) => drawSbLayer(svg, vt, sl),
    });
}

autoBootGeom("euclid2d", mountEuclid2D);

const LucernEuclid2D = { mount: mountEuclid2D };
export default LucernEuclid2D;
