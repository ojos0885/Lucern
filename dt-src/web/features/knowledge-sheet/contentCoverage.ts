import type { KnowledgeSheetPage } from "./types";

/** Compare per-node formula IDs, so equal IDs on two branches cannot mask a loss. */
export function missingSheetContent(root: HTMLElement, page: KnowledgeSheetPage, primaryOnly = false) {
  const seen = new Map<string, Set<string>>();
  const visible = (el: HTMLElement) => {
    if (primaryOnly && el.closest("[data-ks-supplement]")) return false;
    for (let cur: HTMLElement | null = el; cur && cur !== root; cur = cur.parentElement) {
      const style = getComputedStyle(cur);
      if (style.display === "none" || style.visibility === "hidden" || cur.hidden) return false;
    }
    return true;
  };
  root.querySelectorAll<HTMLElement>("[data-node-id]").forEach(el => {
    if (!visible(el)) return;
    const id = el.dataset.nodeId!;
    const ids = seen.get(id) ?? new Set<string>();
    el.querySelectorAll<HTMLElement>("[data-formula-id]").forEach(formula => {
      if (formula.closest("[data-node-id]") === el && visible(formula)) ids.add(formula.dataset.formulaId!);
    });
    seen.set(id, ids);
  });
  return page.nodes.flatMap(node => {
    const ids = seen.get(node.id);
    if (!ids) return [node];
    const formulas = node.formulas?.filter(f => !ids.has(f.id));
    return formulas?.length ? [{ ...node, formulas, slots: undefined }] : [];
  });
}
