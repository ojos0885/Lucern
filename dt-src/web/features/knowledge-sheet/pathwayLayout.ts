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

export interface PathwayLayoutEdge {
  id: string;
  source: string;
  target: string;
  isBackEdge: boolean;
  points: Array<{ x: number; y: number }>;
  labelPos: { x: number; y: number };
  pathD: string;
}

export interface PathwayLayoutResult {
  width: number;
  height: number;
  nodes: Map<string, PathwayLayoutNode>;
  edges: PathwayLayoutEdge[];
}

export interface PathwayLayoutOptions {
  direction?: "LR" | "TB";
  nodeWidth?: number;
  nodeHeight?: number;
  layerGap?: number;
  nodeGap?: number;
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

export function computePathwaySugiyamaLayout(
  nodes: SheetNode[],
  edges: SheetEdge[],
  options?: PathwayLayoutOptions,
): PathwayLayoutResult {
  const direction = options?.direction === "TB" ? "TB" : "LR";
  const nodeWidth = Math.max(120, finiteOr(options?.nodeWidth ?? 210, 210));
  const nodeHeight = Math.max(64, finiteOr(options?.nodeHeight ?? 116, 116));
  const layerGap = Math.max(48, finiteOr(options?.layerGap ?? 92, 92));
  const nodeGap = Math.max(20, finiteOr(options?.nodeGap ?? 34, 34));

  const nonRoot = nodes.filter((n) => n.tier !== "root");
  const visibleNodes = (nonRoot.length > 0 ? nonRoot : nodes).slice().sort(compareNodes);

  const nodeMap = new Map<string, PathwayLayoutNode>();
  if (visibleNodes.length === 0) {
    return {
      width: nodeWidth + 48,
      height: nodeHeight + 48,
      nodes: nodeMap,
      edges: [],
    };
  }

  const visibleIds = new Set(visibleNodes.map((n) => n.id));
  const nodeOrderRank = new Map(visibleNodes.map((n, idx) => [n.id, idx]));

  const validEdges = edges.filter(
    (e) =>
      e.source &&
      e.target &&
      e.source !== e.target &&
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

  // 4. Coordinate assignment
  const maxNodesInLayer = Math.max(1, ...layers.map((l) => l.length));
  const hasChannelEdges = validEdges.some((e) => {
    if (backEdgeIds.has(e.id)) return true;
    const sl = layerById.get(e.source) ?? 0;
    const tl = layerById.get(e.target) ?? 0;
    return Math.abs(tl - sl) > 1;
  });

  const padX = direction === "TB" && hasChannelEdges ? 68 : 28;
  const padY = direction === "LR" && hasChannelEdges ? 64 : 28;

  const contentSpan =
    direction === "LR"
      ? maxNodesInLayer * nodeHeight + Math.max(0, maxNodesInLayer - 1) * nodeGap
      : maxNodesInLayer * nodeWidth + Math.max(0, maxNodesInLayer - 1) * nodeGap;

  for (let l = 0; l <= maxLayer; l += 1) {
    const layerNodes = layers[l];
    const layerSpan =
      direction === "LR"
        ? layerNodes.length * nodeHeight + Math.max(0, layerNodes.length - 1) * nodeGap
        : layerNodes.length * nodeWidth + Math.max(0, layerNodes.length - 1) * nodeGap;
    const crossStart = (contentSpan - layerSpan) / 2;

    layerNodes.forEach((node, orderIdx) => {
      const x =
        direction === "LR"
          ? padX + l * (nodeWidth + layerGap)
          : padX + crossStart + orderIdx * (nodeWidth + nodeGap);
      const y =
        direction === "LR"
          ? padY + crossStart + orderIdx * (nodeHeight + nodeGap)
          : padY + l * (nodeHeight + layerGap);

      nodeMap.set(node.id, {
        id: node.id,
        layer: l,
        order: orderIdx,
        x,
        y,
        width: nodeWidth,
        height: nodeHeight,
      });
    });
  }

  const totalLayers = maxLayer + 1;
  const baseWidth =
    direction === "LR"
      ? padX * 2 + totalLayers * nodeWidth + Math.max(0, totalLayers - 1) * layerGap
      : padX * 2 + contentSpan;
  const baseHeight =
    direction === "LR"
      ? padY * 2 + contentSpan
      : padY * 2 + totalLayers * nodeHeight + Math.max(0, totalLayers - 1) * layerGap;

  // 5. Smooth cubic SVG Bézier edge routing
  const pairSeen = new Map<string, number>();
  let channelIndex = 0;
  const layoutEdges: PathwayLayoutEdge[] = [];

  for (const edge of validEdges) {
    const src = nodeMap.get(edge.source);
    const tgt = nodeMap.get(edge.target);
    if (!src || !tgt) continue;

    const isBackEdge = backEdgeIds.has(edge.id);
    const pairKey = [edge.source, edge.target].sort().join("::");
    const parallelIdx = pairSeen.get(pairKey) ?? 0;
    pairSeen.set(pairKey, parallelIdx + 1);

    const layerDelta = tgt.layer - src.layer;
    const isLongSpan = Math.abs(layerDelta) > 1;
    const sameLayer = layerDelta === 0;

    let p0: { x: number; y: number };
    let p3: { x: number; y: number };
    let c1: { x: number; y: number };
    let c2: { x: number; y: number };
    let labelPos: { x: number; y: number };

    if (isBackEdge || isLongSpan || sameLayer) {
      const ch = channelIndex++;
      const goTopOrLeft = ch % 2 === 0;
      const laneOffset = 28 + Math.floor(ch / 2) * 22;

      if (direction === "LR") {
        p0 = {
          x: src.x + src.width * 0.5,
          y: goTopOrLeft ? src.y : src.y + src.height,
        };
        p3 = {
          x: tgt.x + tgt.width * 0.5,
          y: goTopOrLeft ? tgt.y : tgt.y + tgt.height,
        };
        const arcY = goTopOrLeft
          ? Math.max(16, Math.min(p0.y, p3.y) - laneOffset - 16)
          : Math.min(baseHeight - 16, Math.max(p0.y, p3.y) + laneOffset + 16);
        c1 = { x: p0.x, y: arcY };
        c2 = { x: p3.x, y: arcY };
        labelPos = {
          x: (p0.x + p3.x) * 0.5,
          y: 0.125 * p0.y + 0.375 * c1.y + 0.375 * c2.y + 0.125 * p3.y,
        };
      } else {
        p0 = {
          x: goTopOrLeft ? src.x : src.x + src.width,
          y: src.y + src.height * 0.5,
        };
        p3 = {
          x: goTopOrLeft ? tgt.x : tgt.x + tgt.width,
          y: tgt.y + tgt.height * 0.5,
        };
        const arcX = goTopOrLeft
          ? Math.max(18, Math.min(p0.x, p3.x) - laneOffset - 18)
          : Math.min(baseWidth - 18, Math.max(p0.x, p3.x) + laneOffset + 18);
        c1 = { x: arcX, y: p0.y };
        c2 = { x: arcX, y: p3.y };
        labelPos = {
          x: 0.125 * p0.x + 0.375 * c1.x + 0.375 * c2.x + 0.125 * p3.x,
          y: (p0.y + p3.y) * 0.5,
        };
      }
    } else if (direction === "LR") {
      const portSpread = parallelIdx === 0 ? 0 : parallelIdx % 2 === 1 ? -12 : 12;
      p0 = { x: src.x + src.width, y: src.y + src.height * 0.5 + portSpread };
      p3 = { x: tgt.x, y: tgt.y + tgt.height * 0.5 + portSpread };
      const dx = Math.max(24, Math.abs(p3.x - p0.x) * 0.45);
      c1 = { x: p0.x + dx, y: p0.y };
      c2 = { x: p3.x - dx, y: p3.y };
      labelPos = {
        x: (p0.x + p3.x) * 0.5,
        y: (p0.y + p3.y) * 0.5 - (parallelIdx > 0 ? 10 : 0),
      };
    } else {
      const portSpread = parallelIdx === 0 ? 0 : parallelIdx % 2 === 1 ? -14 : 14;
      p0 = { x: src.x + src.width * 0.5 + portSpread, y: src.y + src.height };
      p3 = { x: tgt.x + tgt.width * 0.5 + portSpread, y: tgt.y };
      const dy = Math.max(24, Math.abs(p3.y - p0.y) * 0.45);
      c1 = { x: p0.x, y: p0.y + dy };
      c2 = { x: p3.x, y: p3.y - dy };
      labelPos = {
        x: (p0.x + p3.x) * 0.5 + (parallelIdx > 0 ? 12 : 0),
        y: (p0.y + p3.y) * 0.5,
      };
    }

    const pathD = `M ${fmt(p0.x)} ${fmt(p0.y)} C ${fmt(c1.x)} ${fmt(c1.y)}, ${fmt(c2.x)} ${fmt(c2.y)}, ${fmt(p3.x)} ${fmt(p3.y)}`;
    layoutEdges.push({
      id: edge.id,
      source: edge.source,
      target: edge.target,
      isBackEdge,
      points: [p0, c1, c2, p3],
      labelPos,
      pathD,
    });
  }

  return {
    width: Math.max(nodeWidth + 48, Math.ceil(baseWidth)),
    height: Math.max(nodeHeight + 48, Math.ceil(baseHeight)),
    nodes: nodeMap,
    edges: layoutEdges,
  };
}
