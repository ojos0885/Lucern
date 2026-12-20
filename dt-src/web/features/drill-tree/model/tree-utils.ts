import i18n from "i18next";
import type { FastAskAnchorRef, FastAskTurn } from "@/lib/reading-fast-ask";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import { safeMathSlice } from "@/shared/ui/InlineMathText";
import type {
  DrillActionKind,
  DrillFormulaStepDetail,
  DrillNodeRequestInput,
  DrillTreeNode,
} from "./types";
import { sanitizeStreamingMathDisplay } from "./math-stream-guard";

export function buildChildrenMap(nodes: DrillTreeNode[]): Map<string, DrillTreeNode[]> {
  const byId = new Set(nodes.map((n) => n.node_id));
  const map = new Map<string, DrillTreeNode[]>();
  for (const node of nodes) {
    if (node.parent_id && byId.has(node.parent_id)) {
      const list = map.get(node.parent_id);
      if (list) list.push(node);
      else map.set(node.parent_id, [node]);
    }
  }
  return map;
}

export function getRootNodes(nodes: DrillTreeNode[]): DrillTreeNode[] {
  const byId = new Set(nodes.map((n) => n.node_id));
  return nodes.filter((n) => !n.parent_id || !byId.has(n.parent_id));
}

export function getAncestorChain(nodes: DrillTreeNode[], nodeId: string): DrillTreeNode[] {
  const byId = new Map(nodes.map((n) => [n.node_id, n]));
  const chain: DrillTreeNode[] = [];
  const visited = new Set<string>();
  let cur: string | null = nodeId;
  while (cur && !visited.has(cur) && chain.length < 16) {
    visited.add(cur);
    const found = byId.get(cur);
    if (!found) break;
    chain.push(found);
    cur = found.parent_id;
  }
  chain.reverse();
  return chain;
}

export function countDescendants(
  childrenMap: Map<string, DrillTreeNode[]>,
  nodeId: string,
  visited = new Set<string>(),
): number {
  if (visited.has(nodeId)) return 0;
  visited.add(nodeId);
  const children = childrenMap.get(nodeId) ?? [];
  let total = children.length;
  for (const child of children) {
    total += countDescendants(childrenMap, child.node_id, visited);
  }
  return total;
}

/** Offer jumps only for pages read by the backend. Quoted page numbers
 * in the learner's prompt or the answer cannot create new destinations. */
export function readingJumpTargets(node: DrillTreeNode): FastAskAnchorRef[] {
  const turn = node.backing_turn;
  const refs = turn?.referenceLocators;
  const materialId = node.material_id || node.anchor?.materialId;
  if (refs == null) {
    if (node.anchor) return [node.anchor];
    return node.page_number && materialId
      ? [{ anchorId: "", materialId, locator: node.page_number, rects: [], quote: "" }]
      : [];
  }
  if (!materialId) return [];
  const labels = new Set(
    Array.from(node.answer_markdown.matchAll(/\[p\.\s*(\d+)\]/gi), (m) => Number(m[1])),
  );
  const sourcePages = Array.from(new Set(refs)).filter(
    (page) => labels.has(page) || page === node.anchor?.locator,
  );
  if (!sourcePages.length && refs.length === 1 && !labels.size) sourcePages.push(refs[0]);
  return sourcePages.map((locator) =>
    node.anchor?.locator === locator && node.anchor.materialId === materialId
      ? node.anchor
      : { anchorId: "", materialId, locator, rects: [], quote: "" },
  );
}

export function fastTurnToRootNode(
  turn: FastAskTurn,
  sessionId: string,
  workspaceId: string,
  materialId: string,
): DrillTreeNode {
  const now = new Date().toISOString();
  return {
    node_id: turn.id,
    parent_id: null,
    session_id: sessionId,
    workspace_id: workspaceId,
    material_id: turn.anchor?.materialId || materialId,
    anchor_quote: turn.contextExcerpt || turn.anchor?.quote || "",
    page_number: turn.locator || null,
    question: turn.question,
    answer_markdown: turn.answer,
    depth: 0,
    action_kind: "root",
    prereq_concepts: turn.prereqConcepts ?? [],
    status: turn.status,
    source: turn.source ?? "llm",
    created_at: now,
    updated_at: now,
    streaming: turn.streaming,
    error_message: turn.errorMessage,
    copyable_prompt: turn.copyablePrompt,
    backing_turn: turn,
    anchor: turn.anchor ?? null,
  };
}

export interface ReadingDrillScope {
  active: boolean;
  sessionId: string;
  workspaceId: string;
  materialId: string;
}

/**
 * Resolve whether persisted in-place drill-tree mode is active and derive
 * (sessionId, workspaceId, materialId) from explicit props or the reading URL.
 *
 * When rendered standalone outside a reading route with no explicit `sessionId` or
 * `enableDrillTree`, returns `active: false` so legacy presentational consumers stay pure.
 */
export function resolveReadingDrillScope(opts: {
  sessionId?: string;
  workspaceId?: string;
  materialId?: string;
  enableDrillTree?: boolean;
  fallbackMaterialId?: string;
  pathname?: string;
  search?: string;
}): ReadingDrillScope {
  const explicitSid = String(opts.sessionId || "").trim();
  const explicitWs = String(opts.workspaceId || "").trim();
  const explicitMat = String(opts.materialId || opts.fallbackMaterialId || "").trim();

  if (typeof window === "undefined" && opts.pathname === undefined) {
    return {
      active: Boolean(opts.enableDrillTree || explicitSid),
      sessionId: explicitSid,
      workspaceId: explicitWs,
      materialId: explicitMat,
    };
  }

  const pathname = opts.pathname ?? (typeof window !== "undefined" ? window.location?.pathname || "" : "");
  const searchStr = opts.search ?? (typeof window !== "undefined" ? window.location?.search || "" : "");
  const search = new URLSearchParams(searchStr);
  const isReadingPath = /\/(?:reading|watching)(?:\/|$)/.test(pathname);
  const readingMatch = /\/reading\/([^/?#]+)(?:\/sessions\/([^/?#]+))?/.exec(pathname);
  const watchingMatch = /\/watching\/([^/?#]+)/.exec(pathname);
  const urlWs = readingMatch?.[1] && !["folders", "materials"].includes(readingMatch[1])
    ? decodeURIComponent(readingMatch[1])
    : "";
  const urlSid = readingMatch?.[2]
    ? decodeURIComponent(readingMatch[2])
    : watchingMatch?.[1]
      ? decodeURIComponent(watchingMatch[1])
      : "";
  const urlMat = search.get("material")?.trim() || "";

  const workspaceId = explicitWs || urlWs || activeWorkspaceId() || "";
  const materialId = explicitMat || urlMat || "";
  const active = Boolean(opts.enableDrillTree || explicitSid || isReadingPath);

  let sessionId = explicitSid || urlSid;
  if (!sessionId && active) {
    const scopePart = materialId || workspaceId || "default";
    sessionId = `reading-drill:${scopePart}`;
  }

  return {
    active,
    sessionId,
    workspaceId,
    materialId,
  };
}

export function parsePageNumber(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value) && value >= 1) {
    return Math.floor(value);
  }
  if (typeof value === "string") {
    const m = /(\d{1,6})/.exec(value.trim());
    if (m) {
      const n = Number(m[1]);
      if (Number.isFinite(n) && n >= 1) return n;
    }
  }
  return null;
}

export function parseFormulaStepEvent(
  detail: DrillFormulaStepDetail | null | undefined,
  language: "zh" | "en",
  defaultParentId: string | null,
): DrillNodeRequestInput | null {
  if (!detail || typeof detail !== "object") return null;

  const rawStepLatex = String(detail.stepLatex ?? detail.step_latex ?? "").trim();
  const formattedStepLatex =
    rawStepLatex && !rawStepLatex.includes("$") ? `$${rawStepLatex}$` : rawStepLatex;
  const rawFormula = String(detail.formula ?? detail.latex ?? detail.tex ?? "").trim();

  const anchorQuote = String(
    detail.anchorQuote ??
      detail.anchor_quote ??
      (formattedStepLatex ||
        rawFormula ||
        detail.excerpt ||
        detail.stepLabel ||
        detail.step_label ||
        ""),
  )
    .trim()
    .slice(0, 1200);

  const stepIndex = detail.stepIndex ?? detail.step_index;
  const stepLabel = String(detail.stepLabel ?? detail.step_label ?? "").trim();
  const explicitQuestion = String(detail.question ?? detail.prompt ?? "").trim();

  let question = explicitQuestion;
  if (!question) {
    const refText = stepLabel || anchorQuote || (stepIndex ? `Step ${stepIndex}` : "");
    if (!refText) return null;
    if (stepIndex && !stepLabel) {
      question =
        i18n.t("v130DrillTree.stepQuestion", { lng: language, stepIndex, refText });
    } else {
      question =
        i18n.t("v130DrillTree.derivationQuestion", { lng: language, refText });
    }
  }

  const pageNumber = parsePageNumber(
    detail.pageNumber ?? detail.page_number ?? detail.locator,
  );
  const parentId =
    String(detail.parentNodeId ?? detail.parent_node_id ?? "").trim() || defaultParentId;
  const rawContext = String(
    detail.contextExcerpt ?? detail.context_excerpt ?? detail.excerpt ?? detail.context ?? "",
  ).trim();
  const contextParts: string[] = [];
  if (rawStepLatex && rawFormula && rawFormula !== rawStepLatex) {
    contextParts.push(rawFormula.includes("$") ? rawFormula : `$${rawFormula}$`);
  }
  if (rawContext) contextParts.push(rawContext);
  const contextExcerpt = contextParts.join("\n").slice(0, 3000);

  return {
    parentId,
    question: question.slice(0, 1000),
    anchorQuote,
    pageNumber,
    contextExcerpt: contextExcerpt || undefined,
    actionKind: "formula_step",
  };
}

const LATEX_COLON_MACRO_RE =
  /^[A-Za-z]:\\(?:mathbb|mathcal|mathbf|mathrm|mathsf|mathfrak|text|operatorname|Omega|Sigma|Gamma|Delta|Lambda|Phi|Psi|Pi|Theta|Xi|Upsilon|alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|iota|kappa|lambda|mu|nu|xi|pi|rho|sigma|tau|upsilon|phi|varphi|chi|psi|omega|infty|partial|nabla|sum|int|oint|prod|frac|dfrac|tfrac|cfrac|sqrt|left|right|to|rightarrow|mapsto|in|notin|subset|subseteq|cup|cap|emptyset|varnothing|forall|exists|ell|hbar)(?![A-Za-z0-9_.\\/])/;

const LATEX_UNC_TAIL_MACRO_RE =
  /^\\(?:end|begin|hline|cline|frac|dfrac|tfrac|cfrac|sqrt|sum|int|oint|prod|lim|log|exp|sin|cos|tan|left|right|text|mathrm|mathbf|mathbb|mathcal|operatorname|vec|hat|bar|tilde|dot|ddot|partial|nabla|cdot|times|pm|mp|le|leq|ge|geq|neq|approx|sim|to|rightarrow|mapsto|infty|quad|qquad|ldots|cdots|vdots|ddots|alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|iota|kappa|lambda|mu|nu|xi|pi|rho|sigma|tau|upsilon|phi|varphi|chi|psi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Phi|Psi|Omega)(?![A-Za-z0-9_.\\/])/;

function sanitizeNoAbsolutePaths(text: string): string {
  return String(text || "")
    .replace(
      /file:\/\/[^\s"'`<>|()[\]{}，。；！？]+(?: [^\s"'`<>|()[\]{}\u4e00-\u9fff]+\/[^\s"'`<>|()[\]{}，。；！？]+)*(?: [^\s"'`<>|()[\]{}\u4e00-\u9fff]+\.[A-Za-z0-9]{1,8})?/gi,
      "[local-path]",
    )
    .replace(
      /(?<![A-Za-z0-9_])[A-Za-z]:(?:\\|\/)[^\s"'`<>|()[\]{}，。；！？]+(?: [^\s"'`<>|()[\]{}\u4e00-\u9fff]+(?:\\|\/)[^\s"'`<>|()[\]{}，。；！？]+)*(?: [^\s"'`<>|()[\]{}\u4e00-\u9fff]+\.[A-Za-z0-9]{1,8})?/g,
      (match, offset: number, fullStr: string) => {
        const tail = match.slice(3);
        if (!tail.includes("\\") && !tail.includes("/") && !tail.includes(".")) {
          const nextCh = fullStr[offset + match.length] ?? "";
          if (nextCh === "{" || LATEX_COLON_MACRO_RE.test(match)) {
            return match;
          }
        }
        return "[local-path]";
      },
    )
    .replace(
      /(?<![A-Za-z0-9_\\}\]&])\\\\[A-Za-z0-9._-]+\\[^\s"'`<>|()（）[\]{}，。；！？]+(?: [^\s"'`<>|()（）[\]{}\u4e00-\u9fff]+\\[^\s"'`<>|()（）[\]{}，。；！？]+)*/g,
      (match, offset: number, fullStr: string) => {
        const sepIdx = match.indexOf("\\", 2);
        if (sepIdx !== -1) {
          const tailWithSlash = match.slice(sepIdx);
          const firstSeg = tailWithSlash.split(" ", 1)[0];
          const firstBody = firstSeg.slice(1);
          if (!firstBody.includes("\\") && !firstBody.includes("/") && !firstBody.includes(".")) {
            if (LATEX_UNC_TAIL_MACRO_RE.test(firstSeg)) {
              return match;
            }
            const restBody = tailWithSlash.slice(1);
            const nextCh = fullStr[offset + match.length] ?? "";
            if (
              !restBody.includes("\\") &&
              !restBody.includes("/") &&
              !restBody.includes(".") &&
              nextCh === "{"
            ) {
              return match;
            }
          }
        }
        return "[local-path]";
      },
    )
    .replace(
      /(?<![A-Za-z0-9_.:/])\/(?:Users|home|var|tmp|opt|etc|private|Volumes|mnt|root|srv)\/[^\s"'`<>|()[\]{}，。；！？]+(?: [^\s"'`<>|()[\]{}\u4e00-\u9fff]+\/[^\s"'`<>|()[\]{}，。；！？]+)*(?: [^\s"'`<>|()[\]{}\u4e00-\u9fff]+\.[A-Za-z0-9]{1,8})?/g,
      "[local-path]",
    );
}

function latexToReadableWikilink(raw: string): string {
  let s = sanitizeNoAbsolutePaths(raw).replace(/\$/g, "");
  for (let i = 0; i < 3; i += 1) {
    const nxt = s.replace(/\\(?:d|t|c)?frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}/g, "($1)÷($2)");
    if (nxt === s) break;
    s = nxt;
  }
  s = s
    .replace(/\\(?:rightarrow|to)\b/g, "→")
    .replace(/\\(?:leq|le)\b/g, "≤")
    .replace(/\\(?:geq|ge)\b/g, "≥")
    .replace(/\\neq\b/g, "≠")
    .replace(/\\approx\b/g, "≈")
    .replace(/\\infty\b/g, "∞")
    .replace(/\\cdot\b/g, "·")
    .replace(/\\times\b/g, "×")
    .replace(/\\pm\b/g, "±")
    .replace(/\\xi\b/g, "ξ")
    .replace(/\\lambda\b/g, "λ")
    .replace(/\\sigma\b/g, "σ")
    .replace(/\\lim\b/g, "lim")
    .replace(/\\(?:text|mathrm|mathbf|operatorname)\s*\{([^{}]*)\}/g, "$1")
    .replace(/\\([A-Za-z]+)/g, " $1 ")
    .replace(/_\{([^{}]+)\}/g, "($1) ")
    .replace(/[\\{}]/g, " ");
  return s;
}

function toWikilinkName(raw: string): string {
  let clean = sanitizeNoAbsolutePaths(raw).replace(/\$[^$]*\$/g, "").trim();
  if (!clean) clean = latexToReadableWikilink(raw);
  return clean
    .replace(/[[\]|#^:/\\<>"?*]+/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 60);
}

function yamlQuote(val: string): string {
  const safe = sanitizeNoAbsolutePaths(val.replace(/\r?\n/g, " ").trim());
  return `"${safe.replace(/\\/g, "\\\\").replace(/"/g, '\\"')}"`;
}

/**
 * Client-side fallback Obsidian/Logseq bidirectional Markdown exporter so export
 * remains resilient even when the backend is temporarily unreachable.
 */
export function buildClientFallbackMarkdown(opts: {
  nodes: DrillTreeNode[];
  rootNodeId?: string | null;
  title?: string;
  sessionId: string;
  workspaceId: string;
  language: "zh" | "en";
}): { filename: string; markdown: string; nodeCount: number; maxDepth: number; concepts: string[] } {
  const parentIds = new Set(opts.nodes.map((n) => n.parent_id).filter(Boolean) as string[]);
  const exportableNodes = opts.nodes.filter(
    (n) => !(n.status === "error" && !n.answer_markdown.trim() && !parentIds.has(n.node_id)),
  );
  const workingNodes = exportableNodes.length > 0 ? exportableNodes : opts.nodes;
  const byId = new Map(workingNodes.map((n) => [n.node_id, n]));
  const childrenMap = buildChildrenMap(workingNodes);
  const roots =
    opts.rootNodeId && byId.has(opts.rootNodeId)
      ? [byId.get(opts.rootNodeId)!]
      : getRootNodes(workingNodes);

  const subtree: DrillTreeNode[] = [];
  const visited = new Set<string>();
  const dfs = (n: DrillTreeNode) => {
    if (visited.has(n.node_id)) return;
    visited.add(n.node_id);
    subtree.push(n);
    for (const c of childrenMap.get(n.node_id) ?? []) dfs(c);
  };
  for (const r of roots) dfs(r);

  const baseDepth = roots.length ? Math.min(...roots.map((r) => r.depth)) : 0;
  const maxDepth = subtree.reduce((acc, n) => Math.max(acc, n.depth - baseDepth), 0);

  const concepts: string[] = [];
  const seen = new Set<string>();
  for (const n of subtree) {
    for (const p of n.prereq_concepts) {
      const w = toWikilinkName(p.label);
      if (w && !seen.has(w.toLowerCase())) {
        seen.add(w.toLowerCase());
        concepts.push(w);
      }
    }
  }

  const primary = roots[0];
  const safePrimaryTitle = primary
    ? sanitizeStreamingMathDisplay(safeMathSlice(primary.question, 48), false).displayText
    : "";
  const noteLabel = i18n.t("v130DrillTree.noteTitle", { lng: opts.language });
  const resolvedTitle = sanitizeNoAbsolutePaths(
    opts.title?.trim() || (safePrimaryTitle ? safePrimaryTitle + " — " + noteLabel : noteLabel),
  );

  const lines: string[] = [
    "---",
    `title: ${yamlQuote(resolvedTitle)}`,
    "type: drill-tree-note",
    "source: lucern-reading",
    `session_id: ${yamlQuote(opts.sessionId || "local")}`,
    `node_count: ${subtree.length}`,
    `max_depth: ${maxDepth}`,
    `exported_at: ${yamlQuote(new Date().toISOString())}`,
    "tags:",
    "  - lucern/drill-tree",
    "  - reading-notes",
  ];
  if (concepts.length) {
    lines.push("concepts:");
    for (const c of concepts.slice(0, 24)) {
      lines.push(`  - ${yamlQuote(`[[${c}]]`)}`);
    }
  }
  lines.push("---", "", `# ${resolvedTitle}`, "");
  if (concepts.length) {
    const lbl = i18n.t("v130DrillTree.linkedConcepts", { lng: opts.language });
    lines.push(`**${lbl}**: ${concepts.slice(0, 16).map((c) => `[[${c}]]`).join(" · ")}`, "");
  }

  const renderVisited = new Set<string>();
  const renderNode = (node: DrillTreeNode, numPath: string, relDepth: number) => {
    if (renderVisited.has(node.node_id)) return;
    renderVisited.add(node.node_id);
    const indent = "  ".repeat(relDepth);
    const childIndent = relDepth > 0 ? "  ".repeat(relDepth + 1) : "";
    const q = sanitizeNoAbsolutePaths(sanitizeStreamingMathDisplay(node.question, false).displayText);
    const anchor = sanitizeNoAbsolutePaths(
      sanitizeStreamingMathDisplay(node.anchor_quote, false).displayText,
    );
    const ans = sanitizeNoAbsolutePaths(
      sanitizeStreamingMathDisplay(node.answer_markdown, false).displayText,
    );

    if (relDepth === 0) {
      lines.push(`## ${numPath}. ${q}`);
    } else {
      const pTag = node.page_number ? ` \`[p.${node.page_number}]\`` : "";
      lines.push(`${indent}- **${numPath}** ${q}${pTag}`);
    }
    if (anchor) {
      const prefix = node.page_number ? `[p.${node.page_number}] ` : "";
      lines.push(`${childIndent}> ${prefix}${anchor.replace(/\r?\n/g, " ").trim()}`);
    }
    if (ans) {
      const paras = ans
        .split(/\n{2,}/)
        .map((p) => p.trim())
        .filter(Boolean);
      for (const para of paras) {
        if (relDepth === 0) {
          lines.push("", para);
        } else {
          const paraLines = para.split(/\r?\n/);
          const firstBullet = /^[-*]\s+(.*)$/.exec(paraLines[0]);
          if (firstBullet) {
            lines.push(`${childIndent}- ${firstBullet[1]}`);
            for (const cont of paraLines.slice(1)) {
              const subBullet = /^[-*]\s+(.*)$/.exec(cont);
              if (subBullet) {
                lines.push(`${childIndent}- ${subBullet[1]}`);
              } else {
                lines.push(`${childIndent}  ${cont}`);
              }
            }
          } else {
            lines.push(`${childIndent}- ${paraLines[0]}`);
            for (const cont of paraLines.slice(1)) {
              lines.push(`${childIndent}  ${cont}`);
            }
          }
        }
      }
    }
    const links = node.prereq_concepts
      .map((p) => toWikilinkName(p.label))
      .filter(Boolean)
      .map((w) => `[[${w}]]`);
    if (links.length) {
      const lbl = i18n.t("v130DrillTree.links", { lng: opts.language });
      lines.push(`${childIndent}- ${lbl}: ${links.join(" · ")}`);
    }
    if (relDepth === 0) lines.push("");

    const children = childrenMap.get(node.node_id) ?? [];
    children.forEach((child, idx) => renderNode(child, `${numPath}.${idx + 1}`, relDepth + 1));
    if (relDepth === 0) lines.push("");
  };

  roots.forEach((root, idx) => renderNode(root, String(idx + 1), 0));

  const slug = resolvedTitle
    .replace(/[^\w\u4e00-\u9fff-]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 64);

  return {
    filename: `${slug || "drill-tree-note"}.md`,
    markdown: `${sanitizeNoAbsolutePaths(lines.join("\n").trimEnd())}\n`,
    nodeCount: subtree.length,
    maxDepth,
    concepts,
  };
}

export function triggerMarkdownDownload(filename: string, markdown: string): void {
  if (typeof window === "undefined" || typeof document === "undefined") return;
  const blob = new Blob([markdown], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename.endsWith(".md") ? filename : `${filename}.md`;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
