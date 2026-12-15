import type { SheetEdge, SheetNode } from "./types";

export interface PathwayLayoutNode {
  id: string;
  layer: number;
  order: number;
  x: number;
  y: number;
  width: number;
  height: number;
}

type Point = { x: number; y: number };
export type PathwaySize = { width: number; height: number };
export interface PathwayLayoutEdge {
  id: string;
  source: string;
  target: string;
  isBackEdge: boolean;
  points: Point[];
  labelWidth: number;
  labelHeight: number;
  labelX: number;
  labelY: number;
  labelPos: { x: number; y: number };
  pathD: string;
}

export interface PathwayLayoutResult {
  width: number;
  height: number;
  nodes: Map<string, PathwayLayoutNode>;
  edges: PathwayLayoutEdge[];
  brokenEdges: string[];
}

export interface PathwayLayoutOptions {
  direction?: "LR" | "TB";
  nodeWidth?: number;
  nodeHeight?: number;
  layerGap?: number;
  nodeGap?: number;
  measuredNodes?: ReadonlyMap<string, PathwaySize>;
  measuredLabels?: ReadonlyMap<string, PathwaySize>;
}

function finiteOr(val: number, fallback: number): number {
  return Number.isFinite(val) ? val : fallback;
}

function fmt(val: number): string {
  return finiteOr(val, 0).toFixed(1);
}

function compareNodes(a: SheetNode, b: SheetNode): number {
  const oa = finiteOr(Number(a.orderIndex ?? 0), 0);
  const ob = finiteOr(Number(b.orderIndex ?? 0), 0);
  if (oa !== ob) return oa - ob;
  return a.id.localeCompare(b.id);
}

// All estimates are unscaled CSS pixels. Replace them with border-box sizes once
// the font and the actual KaTeX, cloze, note and figure contents have settled.
function textWidth(value = "") {
  const text = value.replace(/\\(?:mathrm|text|left|right|frac|dfrac|mathbf|ce|pu|operatorname)/g, "")
    .replace(/\\[a-zA-Z]+/g, "M").replace(/[{}$^_]/g, "");
  return Array.from(text).reduce((n, c) => n + (c.charCodeAt(0) > 255 ? 15 : 8), 0);
}

function nodeSize(n: SheetNode, minWidth: number, minHeight: number): PathwaySize {
  const math = n.formulas ?? [];
  const lines = [n.title, n.subtitle, ...Object.values(n.slots ?? {}).flat(),
    n.redline?.text, n.microExample?.stem, ...(n.microExample?.solutionSteps ?? [])];
  const widest = Math.max(...math.map(f => textWidth(f.latex) + 36), 0);
  const width = Math.max(minWidth, Math.min(360, Math.max(...lines.map(textWidth)) + 50), widest,
    n.figureCrop || n.microExample ? 282 : 0);
  const rows = lines.reduce((sum, text) => sum + Math.ceil(textWidth(text) / (width - 36)), 0);
  const height = 35 + rows * 22 + (n.examTags?.length ? 24 : 0)
    + math.reduce((sum, f) => sum + (/\\(?:d?frac|sum|int)/.test(f.latex) ? 58 : 34), 0)
    + (n.redline ? 18 : 0) + (n.microExample ? 58 : 0) + (n.figureCrop ? 138 : 0);
  return { width, height: Math.max(minHeight, height) };
}

function estimatedLabel(edge: SheetEdge): PathwaySize {
  if (!edge.conditionLabel && !edge.conditionLatex) return { width: 0, height: 0 };
  const w = textWidth(edge.conditionLabel);
  const math = textWidth(edge.conditionLatex);
  const fraction = /\\(?:d?frac|sum|int)/.test((edge.conditionLatex ?? "") + (edge.conditionLabel ?? ""));
  return { width: Math.max(48, Math.min(256, w) + math + 22),
    height: 28 + (fraction ? 26 : 0) + 20 * Math.max(0, Math.ceil(w / 256) - 1) };
}

function measuredSize(measured: PathwaySize | undefined, fallback: PathwaySize) {
  if (!measured || !Number.isFinite(measured.width + measured.height)
    || measured.width <= 0 || measured.height <= 0) return fallback;
  return { width: Math.ceil(measured.width), height: Math.ceil(measured.height) };
}

// Soft elbows stay inside their orthogonal corridor. Keep the actual sampled
// polyline as well, so collision tests and SVG use the same cubic segments.
function trace(route: Point[]) {
  const stops = route.filter((p, i) => !i || p.x !== route[i - 1].x || p.y !== route[i - 1].y);
  const pair = (p: Point) => `${fmt(p.x)} ${fmt(p.y)}`;
  let pathD = `M ${pair(stops[0])}`;
  const points = [stops[0]];
  const toward = (a: Point, b: Point) => {
    const k = Math.min(0.45, 7 / Math.max(1, Math.hypot(b.x - a.x, b.y - a.y)));
    return { x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k };
  };
  function curve(p: Point, c: Point, end: Point) {
    pathD += ` C ${pair(c)} ${pair(c)} ${pair(end)}`;
    for (let j = 1; j <= 12; j++) {
      const t = j / 12, a = (1 - t) ** 3, b = 3 * t * (1 - t), d = t ** 3;
      points.push({ x: a * p.x + b * c.x + d * end.x, y: a * p.y + b * c.y + d * end.y });
    }
  }
  for (let i = 1; i + 1 < stops.length; i++) {
    const p = stops[i], start = toward(p, stops[i - 1]);
    pathD += ` L ${pair(start)}`;
    points.push(start);
    curve(start, p, toward(p, stops[i + 1]));
  }
  const last = stops[stops.length - 1];
  pathD += ` L ${pair(last)}`;
  points.push(last);
  return { pathD, points };
}

function hitsCard(points: Point[], edge: SheetEdge, nodes: Map<string, PathwayLayoutNode>) {
  const obstacles = [...nodes.values()].filter(n => n.id !== edge.source && n.id !== edge.target);
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1], b = points[i];
    // At least 48 samples even on a short, nearly straight edge.
    const count = Math.max(Math.ceil(48 / (points.length - 1)), Math.ceil(Math.hypot(b.x - a.x, b.y - a.y) / 6));
    for (let j = 0; j <= count; j++) {
      const x = a.x + (b.x - a.x) * j / count, y = a.y + (b.y - a.y) * j / count;
      if (obstacles.some(n => x > n.x - 10 && x < n.x + n.width + 10
        && y > n.y - 10 && y < n.y + n.height + 10)) return true;
    }
  }
  return false;
}
export function computePathwaySugiyamaLayout(
  nodes: SheetNode[],
  edges: SheetEdge[],
  options?: PathwayLayoutOptions,
): PathwayLayoutResult {
  const direction = options?.direction === "TB" ? "TB" : "LR";
  const nodeWidth = Math.max(120, finiteOr(options?.nodeWidth ?? 202, 202));
  const nodeHeight = Math.max(64, finiteOr(options?.nodeHeight ?? 96, 96));
  const layerGap = Math.max(52, finiteOr(options?.layerGap ?? 88, 88));
  const nodeGap = Math.max(28, finiteOr(options?.nodeGap ?? 36, 36));
  const known = new Set(nodes.map(n => n.id));
  const brokenEdges = edges.filter(e => !known.has(e.source) || !known.has(e.target)).map(e => e.id);

  const nonRoot = nodes.filter((n) => n.tier !== "root");
  const visibleNodes = (nonRoot.length > 0 ? nonRoot : nodes).slice().sort(compareNodes);

  const nodeMap = new Map<string, PathwayLayoutNode>();
  if (visibleNodes.length === 0) {
    return {
      width: nodeWidth + 48,
      height: nodeHeight + 48,
      nodes: nodeMap,
      edges: [],
      brokenEdges,
    };
  }

  const visibleIds = new Set(visibleNodes.map((n) => n.id));
  const nodeOrderRank = new Map(visibleNodes.map((n, idx) => [n.id, idx]));

  const validEdges = edges.filter(
    (e) =>
      e.source &&
      e.target &&
      visibleIds.has(e.source) &&
      visibleIds.has(e.target),
  );

  // 1. Cycle removal via deterministic DFS back-edge detection
  const adj = new Map<string, SheetEdge[]>();
  for (const id of visibleIds) adj.set(id, []);
  for (const edge of validEdges) {
    adj.get(edge.source)?.push(edge);
  }
  for (const list of adj.values()) {
    list.sort((a, b) => {
      const ra = nodeOrderRank.get(a.target) ?? 0;
      const rb = nodeOrderRank.get(b.target) ?? 0;
      if (ra !== rb) return ra - rb;
      return a.id.localeCompare(b.id);
    });
  }

  const visitState = new Map<string, 0 | 1 | 2>(); // 0=unvisited, 1=visiting, 2=done
  for (const id of visibleIds) visitState.set(id, 0);
  const backEdgeIds = new Set<string>();

  function dfs(u: string): void {
    visitState.set(u, 1);
    for (const edge of adj.get(u) ?? []) {
      const vState = visitState.get(edge.target) ?? 0;
      if (vState === 1) {
        backEdgeIds.add(edge.id);
      } else if (vState === 0) {
        dfs(edge.target);
      }
    }
    visitState.set(u, 2);
  }

  for (const n of visibleNodes) {
    if (visitState.get(n.id) === 0) {
      dfs(n.id);
    }
  }

  // 2. Longest-path layer assignment on acyclic forward edges
  const dagOut = new Map<string, string[]>();
  const inDeg = new Map<string, number>();
  for (const id of visibleIds) {
    dagOut.set(id, []);
    inDeg.set(id, 0);
  }
  for (const edge of validEdges) {
    if (backEdgeIds.has(edge.id)) continue;
    dagOut.get(edge.source)?.push(edge.target);
    inDeg.set(edge.target, (inDeg.get(edge.target) ?? 0) + 1);
  }

  const layerById = new Map<string, number>();
  for (const id of visibleIds) layerById.set(id, 0);

  const queue: string[] = visibleNodes
    .filter((n) => (inDeg.get(n.id) ?? 0) === 0)
    .map((n) => n.id);

  let qHead = 0;
  while (qHead < queue.length) {
    const u = queue[qHead++];
    const uLayer = layerById.get(u) ?? 0;
    for (const v of dagOut.get(u) ?? []) {
      const nextLayer = Math.max(layerById.get(v) ?? 0, uLayer + 1);
      layerById.set(v, nextLayer);
      const deg = (inDeg.get(v) ?? 1) - 1;
      inDeg.set(v, deg);
      if (deg === 0) {
        queue.push(v);
      }
    }
  }

  const maxLayer = Math.max(0, ...layerById.values());
  const layers: SheetNode[][] = Array.from({ length: maxLayer + 1 }, () => []);
  for (const node of visibleNodes) {
    const l = layerById.get(node.id) ?? 0;
    layers[l].push(node);
  }
  for (const layerNodes of layers) {
    layerNodes.sort(compareNodes);
  }

  // 3. Barycenter crossing minimization (3 forward + backward sweeps)
  const forwardNeighbors = new Map<string, string[]>();
  const backwardNeighbors = new Map<string, string[]>();
  for (const id of visibleIds) {
    forwardNeighbors.set(id, []);
    backwardNeighbors.set(id, []);
  }
  for (const edge of validEdges) {
    if (backEdgeIds.has(edge.id)) continue;
    forwardNeighbors.get(edge.target)?.push(edge.source);
    backwardNeighbors.get(edge.source)?.push(edge.target);
  }

  const orderIndexInLayer = new Map<string, number>();
  const refreshLayerIndices = () => {
    for (const layerNodes of layers) {
      layerNodes.forEach((n, idx) => orderIndexInLayer.set(n.id, idx));
    }
  };
  refreshLayerIndices();

  for (let sweep = 0; sweep < 3; sweep += 1) {
    // Forward pass (layer 1..maxLayer)
    for (let l = 1; l <= maxLayer; l += 1) {
      layers[l].sort((a, b) => {
        const na = forwardNeighbors.get(a.id) ?? [];
        const nb = forwardNeighbors.get(b.id) ?? [];
        const ba =
          na.length > 0
            ? na.reduce((sum, id) => sum + (orderIndexInLayer.get(id) ?? 0), 0) / na.length
            : orderIndexInLayer.get(a.id) ?? 0;
        const bb =
          nb.length > 0
            ? nb.reduce((sum, id) => sum + (orderIndexInLayer.get(id) ?? 0), 0) / nb.length
            : orderIndexInLayer.get(b.id) ?? 0;
        if (Math.abs(ba - bb) > 1e-4) return ba - bb;
        return compareNodes(a, b);
      });
      refreshLayerIndices();
    }

    // Backward pass (layer maxLayer-1..0)
    for (let l = maxLayer - 1; l >= 0; l -= 1) {
      layers[l].sort((a, b) => {
        const na = backwardNeighbors.get(a.id) ?? [];
        const nb = backwardNeighbors.get(b.id) ?? [];
        const ba =
          na.length > 0
            ? na.reduce((sum, id) => sum + (orderIndexInLayer.get(id) ?? 0), 0) / na.length
            : orderIndexInLayer.get(a.id) ?? 0;
        const bb =
          nb.length > 0
            ? nb.reduce((sum, id) => sum + (orderIndexInLayer.get(id) ?? 0), 0) / nb.length
            : orderIndexInLayer.get(b.id) ?? 0;
        if (Math.abs(ba - bb) > 1e-4) return ba - bb;
        return compareNodes(a, b);
      });
      refreshLayerIndices();
    }
  }

  // Work in main/cross coordinates, transposing both the boxes and routes for TB.
  const lr = direction === "LR";
  const point = (u: number, v: number): Point => lr ? { x: u, y: v } : { x: v, y: u };
  const main = (s: PathwaySize) => lr ? s.width : s.height;
  const cross = (s: PathwaySize) => lr ? s.height : s.width;
  const sizes = new Map(visibleNodes.map(n => [n.id,
    measuredSize(options?.measuredNodes?.get(n.id), nodeSize(n, nodeWidth, nodeHeight))]));
  const labels = new Map(validEdges.map(e => [e.id,
    measuredSize(options?.measuredLabels?.get(e.id), estimatedLabel(e))]));
  const spans = layers.map(group => Math.max(...group.map(n => main(sizes.get(n.id)!))));
  const stacks = layers.map(group => group.reduce((h, n) => h + cross(sizes.get(n.id)!), 0)
    + (group.length - 1) * nodeGap);
  const adjacent = layers.map(() => [] as SheetEdge[]);
  const outside: SheetEdge[] = [];
  for (const edge of validEdges) {
    const from = layerById.get(edge.source)!, to = layerById.get(edge.target)!;
    if (backEdgeIds.has(edge.id) || to !== from + 1) outside.push(edge);
    else adjacent[from].push(edge);
  }

  // Reserve a strip in each gutter for labels. Independent outside rails have
  // their own departure and arrival tracks, beyond even the widest card.
  const port = layers.map(() => ({ enter: 0, leave: 0 }));
  const tracks = new Map<string, { start: number; end: number }>();
  for (const edge of outside) {
    tracks.set(edge.id, {
      start: 22 + 8 * port[layerById.get(edge.source)!].leave++,
      end: 22 + 8 * port[layerById.get(edge.target)!].enter++,
    });
  }
  let depth = Math.max(...stacks);
  const starts: number[] = [];
  const gutters: number[] = [];
  let extent = 20 + 8 * port[0].enter + (port[0].enter ? 14 : 0);
  layers.forEach((_, i) => {
    starts[i] = extent;
    extent += spans[i];
    if (i === maxLayer) return;
    const group = adjacent[i];
    const labelSizes = group.map(e => labels.get(e.id)!);
    const gap = Math.max(layerGap, Math.max(0, ...labelSizes.map(main)) + 44);
    depth = Math.max(depth, labelSizes.reduce((h, size) => h + cross(size) + 12, 0));
    extent += 8 * port[i].leave;
    gutters[i] = extent + gap / 2;
    extent += gap + 8 * port[i + 1].enter;
  });
  extent += 20 + 8 * port[maxLayer].leave + (port[maxLayer].leave ? 14 : 0);
  const rail = new Map<string, number>();
  let before = 16, after = 16;
  for (const edge of outside) {
    const thickness = Math.max(26, cross(labels.get(edge.id)!) + 14);
    if (backEdgeIds.has(edge.id)) {
      rail.set(edge.id, -before - thickness / 2);
      before += thickness;
    } else {
      rail.set(edge.id, depth + after + thickness / 2);
      after += thickness;
    }
  }

  layers.forEach((group, i) => {
    let v = before + (depth - stacks[i]) / 2;
    group.forEach((n, order) => {
      const size = sizes.get(n.id)!;
      const xy = point(starts[i] + (spans[i] - main(size)) / 2, v);
      nodeMap.set(n.id, { id: n.id, layer: i, order, ...xy, ...size });
      v += cross(size) + nodeGap;
    });
  });
  const center = (n: PathwayLayoutNode) => (lr ? n.y : n.x) + cross(n) / 2;
  const desired = (e: SheetEdge) =>
    (center(nodeMap.get(e.source)!) + center(nodeMap.get(e.target)!)) / 2;
  const anchors = new Map<string, number>();
  // Slide a label away from the preferred midpoint when an earlier rectangle
  // blocks it. Leave enough room for all remaining labels in the same gutter.
  for (const group of adjacent) {
    group.sort((a, b) => desired(a) - desired(b) || a.id.localeCompare(b.id));
    let free = before;
    let remaining = group.reduce((sum, e) => sum + cross(labels.get(e.id)!) + 12, 0);
    for (const e of group) {
      const half = cross(labels.get(e.id)!) / 2 + 6;
      remaining -= half * 2;
      const v = Math.max(free + half, Math.min(desired(e), before + depth - remaining - half));
      anchors.set(e.id, v);
      free = v + half;
    }
  }

  const layoutEdges: PathwayLayoutEdge[] = [];
  let left = 0, right = extent;
  for (const edge of validEdges) {
    const src = nodeMap.get(edge.source)!, tgt = nodeMap.get(edge.target)!;
    const srcU = (lr ? src.x : src.y) + main(src), tgtU = lr ? tgt.x : tgt.y;
    const a = center(src), b = center(tgt);
    const label = labels.get(edge.id)!;
    const outer = tracks.get(edge.id);
    const start = starts[src.layer] + spans[src.layer] + (outer?.start ?? 18);
    const end = starts[tgt.layer] - (outer?.end ?? 18);
    let u = outer ? (start + end) / 2 : gutters[src.layer];
    let v = outer ? before + rail.get(edge.id)! : anchors.get(edge.id)!;
    const through = () => trace([point(srcU, a), point(start, a), point(start, v),
      point(end, v), point(end, b), point(tgtU, b)]);
    let line = through();
    if (hitsCard(line.points, edge, nodeMap)) {
      const reserve = Math.max(28, cross(label) + 14);
      v = before + depth + after + reserve / 2;
      after += reserve;
      u = (start + end) / 2;
      line = through();
    }
    const pos = point(u, v);
    left = Math.min(left, u - main(label) / 2 - 10);
    right = Math.max(right, u + main(label) / 2 + 10);
    layoutEdges.push({ id: edge.id, source: edge.source, target: edge.target,
      isBackEdge: backEdgeIds.has(edge.id), ...line, labelPos: pos,
      labelX: pos.x, labelY: pos.y, labelWidth: label.width, labelHeight: label.height });
  }
  if (left < 0) {
    const delta = point(-left, 0);
    for (const n of nodeMap.values()) { n.x += delta.x; n.y += delta.y; }
    for (const e of layoutEdges) {
      e.labelX = e.labelPos.x += delta.x;
      e.labelY = e.labelPos.y += delta.y;
      for (const p of e.points) { p.x += delta.x; p.y += delta.y; }
      e.pathD = e.pathD.replace(/(-?[\d.]+) (-?[\d.]+)/g, (_, x, y) =>
        `${fmt(Number(x) + delta.x)} ${fmt(Number(y) + delta.y)}`);
    }
  }
  return { width: lr ? right - left : depth + before + after,
    height: lr ? depth + before + after : right - left,
    nodes: nodeMap, edges: layoutEdges, brokenEdges };
}
