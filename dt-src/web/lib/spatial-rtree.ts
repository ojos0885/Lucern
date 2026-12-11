/**
 * Zero-dependency 2D Spatial R-Tree (STR bulk-loaded) for Infinite Mind-Map Studio (R87 · M2).
 *
 * Queries viewport + 20% buffer intersections in sub-millisecond O(log N) time
 * across 2,000+ cards without pulling third-party npm packages into the bundle.
 */

export interface BBox2D {
  minX: number;
  minY: number;
  maxX: number;
  maxY: number;
}

export interface SpatialEntry<T> extends BBox2D {
  item: T;
}

interface RTreeNode<T> extends BBox2D {
  leaf: boolean;
  height: number;
  children: Array<RTreeNode<T> | SpatialEntry<T>>;
}

function intersects(a: BBox2D, b: BBox2D): boolean {
  return a.minX <= b.maxX && a.maxX >= b.minX && a.minY <= b.maxY && a.maxY >= b.minY;
}

function computeBounds(items: readonly BBox2D[]): BBox2D {
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const item of items) {
    if (item.minX < minX) minX = item.minX;
    if (item.minY < minY) minY = item.minY;
    if (item.maxX > maxX) maxX = item.maxX;
    if (item.maxY > maxY) maxY = item.maxY;
  }
  return { minX, minY, maxX, maxY };
}

export function expandViewportRect(rect: BBox2D, bufferFraction = 0.2): BBox2D {
  const padX = Math.max(80, (rect.maxX - rect.minX) * bufferFraction);
  const padY = Math.max(80, (rect.maxY - rect.minY) * bufferFraction);
  return {
    minX: rect.minX - padX,
    minY: rect.minY - padY,
    maxX: rect.maxX + padX,
    maxY: rect.maxY + padY,
  };
}

export class SpatialRTree<T> {
  private readonly maxEntries: number;
  private root: RTreeNode<T> | null = null;

  constructor(maxEntries = 9) {
    this.maxEntries = Math.max(4, maxEntries);
  }

  load(entries: readonly SpatialEntry<T>[]): this {
    if (!entries.length) {
      this.root = null;
      return this;
    }
    this.root = this.buildLevel([...entries], 1, true);
    return this;
  }

  private buildLevel(
    items: Array<RTreeNode<T> | SpatialEntry<T>>,
    height: number,
    isLeaf: boolean,
  ): RTreeNode<T> {
    if (items.length <= this.maxEntries) {
      const bounds = computeBounds(items);
      return {
        ...bounds,
        leaf: isLeaf,
        height,
        children: items,
      };
    }

    // Sort-Tile-Recursive (STR) packing: sort X slices, then sort Y inside each slice.
    const M = this.maxEntries;
    const nodeCount = Math.ceil(items.length / M);
    const sliceCount = Math.ceil(Math.sqrt(nodeCount));
    const sliceCapacity = sliceCount * M;

    items.sort((a, b) => (a.minX + a.maxX) - (b.minX + b.maxX));
    const parents: RTreeNode<T>[] = [];
    for (let i = 0; i < items.length; i += sliceCapacity) {
      const slice = items.slice(i, i + sliceCapacity);
      slice.sort((a, b) => (a.minY + a.maxY) - (b.minY + b.maxY));
      for (let j = 0; j < slice.length; j += M) {
        const chunk = slice.slice(j, j + M);
        const bounds = computeBounds(chunk);
        parents.push({
          ...bounds,
          leaf: isLeaf,
          height,
          children: chunk,
        });
      }
    }
    return this.buildLevel(parents, height + 1, false);
  }

  search(viewport: BBox2D): T[] {
    if (!this.root || !intersects(this.root, viewport)) return [];
    const results: T[] = [];
    const stack: RTreeNode<T>[] = [this.root];
    while (stack.length > 0) {
      const node = stack.pop()!;
      if (node.leaf) {
        for (const child of node.children as SpatialEntry<T>[]) {
          if (intersects(child, viewport)) {
            results.push(child.item);
          }
        }
      } else {
        for (const child of node.children as RTreeNode<T>[]) {
          if (intersects(child, viewport)) {
            stack.push(child);
          }
        }
      }
    }
    return results;
  }
}

/**
 * Clean tree auto-layout helper for hierarchical nodes (re-positions nodes
 * into a collision-free left-to-right mind-map tree while preserving freeform orphans).
 */
export function computeTreeAutoLayout<
  T extends { id: string; parent_id: string; x: number; y: number; width: number; height: number },
>(nodes: readonly T[], startX = 80, startY = 80, hGap = 80, vGap = 32): Map<string, { x: number; y: number }> {
  const result = new Map<string, { x: number; y: number }>();
  if (!nodes.length) return result;
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const childrenMap = new Map<string, T[]>();
  const roots: T[] = [];

  for (const n of nodes) {
    if (n.parent_id && byId.has(n.parent_id) && n.parent_id !== n.id) {
      const list = childrenMap.get(n.parent_id) ?? [];
      list.push(n);
      childrenMap.set(n.parent_id, list);
    } else {
      roots.push(n);
    }
  }
  roots.sort((a, b) => a.y - b.y || a.x - b.x);
  for (const list of childrenMap.values()) {
    list.sort((a, b) => a.y - b.y || a.x - b.x);
  }

  const visited = new Set<string>();
  let cursorY = startY;

  const place = (node: T, depthX: number): number => {
    if (visited.has(node.id)) return cursorY;
    visited.add(node.id);
    const kids = (childrenMap.get(node.id) ?? []).filter((k) => !visited.has(k.id));
    if (!kids.length) {
      const y = cursorY;
      cursorY += Math.max(90, node.height) + vGap;
      result.set(node.id, { x: depthX, y });
      return y;
    }
    const childYs = kids.map((k) => place(k, depthX + Math.max(240, node.width) + hGap));
    const y = (childYs[0] + childYs[childYs.length - 1]) * 0.5;
    result.set(node.id, { x: depthX, y });
    return y;
  };

  for (const root of roots) {
    place(root, startX);
  }
  for (const n of nodes) {
    if (!visited.has(n.id)) {
      place(n, startX);
    }
  }
  return result;
}
