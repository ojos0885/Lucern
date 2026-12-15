import type { KnowledgeSheetPage } from "./types";

function allocatePrintPageId(basePageId: string, serialStart: number, used: Set<string>): string {
  let serial = serialStart;
  let pageId: string;
  do {
    const suffix = "_print_" + serial++;
    pageId = basePageId.slice(0, 48 - suffix.length) + suffix;
  } while (used.has(pageId));
  used.add(pageId);
  return pageId;
}

function partitionContrastMatrixPage(page: KnowledgeSheetPage, used: Set<string>): KnowledgeSheetPage[] {
  const groups = page.contrastMatrix?.groups ?? [];
  if (groups.length === 0) return [page];

  if (groups.length >= 2) {
    const mid = Math.ceil(groups.length / 2);
    const slices = [groups.slice(0, mid), groups.slice(mid)];
    return slices.map((slice, i) => ({
      ...page,
      pageId: allocatePrintPageId(page.pageId, i + 1, used),
      title: `${page.title} (${i + 1}/2)`,
      contrastMatrix: { groups: slice },
      footerModule: i === 1 ? page.footerModule : undefined,
    }));
  }

  const grp = groups[0];
  const rows = grp.rows ?? [];
  if (rows.length < 4) return [page];
  const mid = Math.ceil(rows.length / 2);
  const slices = [rows.slice(0, mid), rows.slice(mid)];
  return slices.map((slice, i) => ({
    ...page,
    pageId: allocatePrintPageId(page.pageId, i + 1, used),
    title: `${page.title} (${i + 1}/2)`,
    contrastMatrix: { groups: [{ ...grp, rows: slice }] },
    footerModule: i === 1 ? page.footerModule : undefined,
  }));
}

/** Bisect only at a complete sibling-subtree boundary. Never cut a diagram or card. */
export function partitionPrintPage(page: KnowledgeSheetPage, used: Set<string>): KnowledgeSheetPage[] {
  if (page.primaryArchetype === "contrast_matrix") {
    return partitionContrastMatrixPage(page, used);
  }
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
    const pageId = allocatePrintPageId(page.pageId, i + 1, used);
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
