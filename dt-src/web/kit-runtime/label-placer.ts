export interface LabelAnchorInput { id: string; text: string; ax: number; ay: number; nx?: number; ny?: number; width?: number; height?: number; fixed?: 1; }
export interface Segment2D { x1: number; y1: number; x2: number; y2: number; }
export interface LabelBounds { minX: number; minY: number; maxX: number; maxY: number; }
export interface PlacedLabel { id: string; x: number; y: number; width: number; height: number; slotIdx: number; cost: number; leader: { x1: number; y1: number; x2: number; y2: number } | null; }
export interface LabelPlacerOptions { isDragging?: boolean; reducedMotion?: boolean; prevPlaced?: ReadonlyMap<string, PlacedLabel>; widthCache?: Map<string, number>; margin?: number; }

export const { min: mn, max: mx, abs: ab, sqrt: sq, hypot: hy, cos: cs, sin: sn, atan2: at2, PI, SQRT1_2: H } = Math;
const RAD = [16, 26, 38], DIRS: readonly (readonly [number, number])[] = [[1, 0], [H, H], [0, 1], [-H, H], [-1, 0], [-H, -H], [0, -1], [H, -H]];

export function estimateTextWidth(t: string, sz = 13): number {
  let w = 0;
  for (let i = 0; i < t.length; i++) { const c = t.charCodeAt(i); w += c >= 0x2e80 ? 0.96 : c >= 65 && c <= 90 ? 0.62 : 0.52; }
  return mx(14, w * sz + 4);
}

export function cacheSvgTextWidths(svg: SVGElement, cache: Map<string, number>): void {
  svg.querySelectorAll("text[data-lbl-key]").forEach((el) => {
    const k = el.getAttribute("data-lbl-key");
    if (!k || cache.has(k)) return;
    try { const l = (el as SVGTextElement).getComputedTextLength(); if (l > 0 && l < 1e9) cache.set(k, l + 4); } catch { /* ignore */ }
  });
}

export function placeLabels(items: readonly LabelAnchorInput[], segs: readonly Segment2D[], b: LabelBounds, opts?: LabelPlacerOptions): PlacedLabel[] {
  const n = items.length; if (!n) return [];
  const m = opts?.margin ?? 2, drag = !!opts?.isDragging, red = !!opts?.reducedMotion, prevP = opts?.prevPlaced, cache = opts?.widthCache;
  type St = { id: string; x: number; y: number; w: number; h: number; ax: number; ay: number; nx: number; ny: number; s: number; c: number; e: number; f?: 1; p?: PlacedLabel };
  const L: St[] = items.map((it) => {
    const rx = it.nx ?? 0, ry = it.ny ?? -1, nl = hy(rx, ry);
    return { id: it.id, x: it.ax, y: it.ay, w: 0.5 * (it.width ?? cache?.get(it.id + "|" + it.text) ?? estimateTextWidth(it.text)), h: 0.5 * (it.height ?? 16), ax: it.ax, ay: it.ay, nx: nl > 1e-6 ? rx / nl : 0, ny: nl > 1e-6 ? ry / nl : -1, s: it.fixed ? -2 : 0, c: 0, e: 0, f: it.fixed, p: drag && !it.fixed ? prevP?.get(it.id) : undefined };
  });

  const sPre = segs.map((g) => [mn(g.x1, g.x2) - 14, mx(g.x1, g.x2) + 14, mn(g.y1, g.y2) - 14, mx(g.y1, g.y2) + 14, g.x1, g.y1, g.x2, g.y2] as const);

  const ov = (cx: number, cy: number, a: St, q: St) => {
    const ox = mn(cx + a.w + m, q.x + q.w) - mx(cx - a.w - m, q.x - q.w), oy = ox > 0 ? mn(cy + a.h + m, q.y + q.h) - mx(cy - a.h - m, q.y - q.h) : 0;
    return oy > 0 ? ox * oy : 0;
  };
  const cl = (v: number, lo: number, hi: number, h: number) => (lo + h <= hi - h ? mn(hi - h, mx(lo + h, v)) : 0.5 * (lo + hi));
  const cX = (x: number, a: St) => cl(x, b.minX, b.maxX, a.w), cY = (y: number, a: St) => cl(y, b.minY, b.maxY, a.h);
  const pSeg = (px: number, py: number, x1: number, y1: number, x2: number, y2: number) => {
    const vx = x2 - x1, vy = y2 - y1, l2 = vx * vx + vy * vy;
    const t = l2 < 1e-9 ? 0 : mn(1, mx(0, ((px - x1) * vx + (py - y1) * vy) / l2));
    return hy(px - (x1 + t * vx), py - (y1 + t * vy));
  };
  const score = (i: number, cx: number, cy: number, dx: number, dy: number, r: number, full: boolean) => {
    const a = L[i], ob = ab(cx - cX(cx, a)) + ab(cy - cY(cy, a)), lim = full ? i : n;
    let c = 0.4 * r + 6 * (1 - (dx * a.nx + dy * a.ny)) + 1e5 * ob;
    for (let j = 0; j < lim; j++) if (j !== i) { const o = ov(cx, cy, a, L[j]); if (o > 0) c += 500 + 20 * o; }
    if (full) {
      for (let s = 0; s < sPre.length; s++) {
        const g = sPre[s];
        if (cx >= g[0] && cx <= g[1] && cy >= g[2] && cy <= g[3]) {
          const d = pSeg(cx, cy, g[4], g[5], g[6], g[7]);
          if (d < 12) c += 35 * (12 - d);
        }
      }
      for (let j = 0; j < n; j++) { const q = L[j], s = +(j === i); if (ab(q.ax - cx) <= a.w + 4 + 2 * s && ab(q.ay - cy) <= a.h + 4 + 2 * s) c += s ? 600 : 180; }
    } else {
      for (let j = 0; j < n; j++) if (j !== i) {
        const q = L[j], d = pSeg(q.x, q.y, a.ax, a.ay, cx, cy);
        if (d < 8) c += 500 + 80 * (8 - d);
        if (j < i && (q.e || hy(q.x - q.ax, q.y - q.ay) > 44)) {
          const d2 = pSeg(cx, cy, q.ax, q.ay, q.x, q.y);
          if (d2 < 8) c += 500 + 80 * (8 - d2);
        }
      }
    }
    return c;
  };
  for (let i = 0; i < n; i++) {
    const a = L[i], ps = a.p?.slotIdx ?? -1;
    if (a.f) continue;
    let bS = 0, bC = Infinity, bX = 0, bY = 0, pC = Infinity, pX = 0, pY = 0;
    for (let s = 0; s < 27; s++) {
      const r = RAD[s % 3], d = s < 3 ? null : DIRS[((s - 3) / 3) | 0], dx = d ? d[0] : a.nx, dy = d ? d[1] : a.ny, cx = a.ax + dx * r, cy = a.ay + dy * r, c = score(i, cx, cy, dx, dy, r, true);
      if (c < bC) { bC = c; bS = s; bX = cx; bY = cy; }
      if (s === ps) { pC = c; pX = cx; pY = cy; }
    }
    if (ps >= 0 && ps !== bS && bC >= 0.78 * pC) { bS = ps; bX = pX; bY = pY; }
    a.x = cX(bX, a); a.y = cY(bY, a); a.s = bS; a.c = bC;
  }

  for (let rd = 0; rd < 4; rd++) {
    let mv = false;
    for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
      const a = L[i], q = L[j]; if ((a.f && q.f) || ov(a.x, a.y, a, q) <= 0) continue;
      const dx = q.x - a.x, dy = q.y - a.y, d = hy(dx, dy), k = d < 1e-6 ? 0 : 2 / d, sx = d < 1e-6 ? 2 : dx * k, sy = dy * k;
      const push = (u: St, s: number) => { if (!u.f) { u.x = cX(u.x + s * sx, u); u.y = cY(u.y + s * sy, u); } };
      push(a, -1); push(q, 1); mv = true;
    }
    if (!mv) break;
  }

  for (let i = 0; i < n; i++) {
    const a = L[i]; if (a.f || !L.some((q, j) => j !== i && ov(a.x, a.y, a, q) > 0)) continue;
    let bx = a.x, by = a.y, bc = Infinity; const baseA = at2(a.ny, a.nx);
    ring: for (let r = 56; r <= 144; r += 22) {
      const st = r <= 78 ? 16 : 24;
      for (let ai = 0; ai < st; ai++) {
        const ang = baseA + (ai * PI * 2) / st, dx = cs(ang), dy = sn(ang), cx = cX(a.ax + dx * r, a), cy = cY(a.ay + dy * r, a), c = score(i, cx, cy, dx, dy, r, false);
        if (c < 500) { bx = cx; by = cy; bc = c; break ring; }
        if (c < bc) { bc = c; bx = cx; by = cy; }
      }
    }
    a.x = bx; a.y = by; a.s = -1; a.c = bc; a.e = 1;
  }

  return L.map((a, i) => {
    const prev = !red ? a.p : undefined;
    if (prev) {
      const lx = cX(prev.x + (a.x - prev.x) * 0.28, a), ly = cY(prev.y + (a.y - prev.y) * 0.28, a);
      let j = 0; while (j < i && ov(lx, ly, a, L[j]) <= 0) j++;
      if (j === i) { a.x = lx; a.y = ly; }
    }
    const dx = a.x - a.ax, dy = a.y - a.ay, tE = a.e || hy(dx, dy) > 44 ? mx(0, 1 - 1 / mx(ab(dx) / (a.w + 2), ab(dy) / (a.h + 2))) : -1;
    return { id: a.id, x: a.x, y: a.y, width: a.w * 2, height: a.h * 2, slotIdx: a.s, cost: a.c, leader: tE >= 0 ? { x1: a.ax, y1: a.ay, x2: a.ax + dx * tE, y2: a.ay + dy * tE } : null };
  });
}
