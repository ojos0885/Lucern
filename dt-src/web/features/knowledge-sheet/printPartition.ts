import type { KnowledgeSheetPage } from "./types";

/** Bisect only at a complete sibling-subtree boundary. Never cut a diagram or card. */
export function partitionPrintPage(page: KnowledgeSheetPage, used: Set<string>): KnowledgeSheetPage[] {
  if (page.primaryArchetype !== "brace_taxonomy") return [page];
  const root = page.nodes.find(n => n.tier === "root");
  if (!root) return [page];
  const children = (id: string) => page.nodes.filter(n => n.parentId === id)
    .sort((a, b) => (a.orderIndex ?? 0) - (b.orderIndex ?? 0));
  const branches = children(root.id);
  const trunk = branches.length === 1 ? [root, branches[0]] : [root];
  const units = branches.length === 1 ? children(branches[0].id) : branches;
  if (units.length < 2) return [page];
  const mid = Math.ceil(units.length / 2);
  const parts = [units.slice(0, mid), units.slice(mid)].map((part, i) => {
    const ids = new Set(trunk.map(n => n.id));
    const queue = [...part];
    while (queue.length) {
      const node = queue.pop()!;
      if (ids.has(node.id)) continue;
      ids.add(node.id);
      queue.push(...children(node.id));
    }
    let serial = i + 1;
    let pageId: string;
    do {
      const suffix = "_print_" + serial++;
      pageId = page.pageId.slice(0, 48 - suffix.length) + suffix;
    } while (used.has(pageId));
    used.add(pageId);
    return {
      ...page, pageId, title: page.title + " · " + part[0].title,
      nodes: page.nodes.filter(n => ids.has(n.id)),
      edges: page.edges.filter(e => ids.has(e.source) && ids.has(e.target)),
      footerModule: i === 1 ? page.footerModule : undefined,
    };
  });
  const retained = new Set(parts.flatMap(p => p.nodes.map(n => n.id)));
  const links = new Set(parts.flatMap(p => p.edges.map(e => e.id)));
  if (page.nodes.some(n => !retained.has(n.id)) ||
      page.edges.some(e => e.kind !== "brace_child" && !links.has(e.id))) return [page];
  return parts;
}
