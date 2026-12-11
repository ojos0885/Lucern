/**
 * TeX source back-out for rendered maths.
 *
 * rehype-katex turns `$…$` into `<span class="katex">` HTML and throws the TeX
 * away — it survives only inside the hidden MathML `<annotation
 * encoding="application/x-tex">`. So "copy the formula source" used to mean
 * selecting the rendered glyphs and getting `x2+y2` back instead of
 * `x^2 + y^2`, which is useless for pasting into another tool.
 *
 * This plugin runs after rehype-katex and moves that annotation onto the two
 * nodes the renderer actually controls:
 *
 *   - `.katex-display` → `data-tex` + `data-math-display="true"`: the answer
 *     renderer draws a copy affordance next to it (display formulas are where
 *     copying matters — a long integral is not retyped).
 *   - `.katex` → `data-tex`: inline formulas stay visually untouched but keep
 *     their source one attribute away, so a select-then-copy or a future
 *     affordance does not need a second parse.
 *
 * It also wraps KaTeX's `katex-error` output. With `throwOnError: false` KaTeX
 * degrades a broken formula to its raw source painted in an error colour —
 * colour alone, and only after the learner notices "that looks odd". The
 * wrapper adds a text badge, so the state is legible without relying on hue
 * (DESIGN.md: 状态不能只靠颜色).
 */

type HastNode = {
  type: string;
  tagName?: string;
  value?: string;
  properties?: Record<string, unknown>;
  children?: HastNode[];
};

const TEX_ENCODING = "application/x-tex";

function classList(node: HastNode): string[] {
  const raw = node.properties?.className;
  if (Array.isArray(raw)) return raw.map(String);
  if (typeof raw === "string") return raw.split(/\s+/).filter(Boolean);
  return [];
}

function textOf(node: HastNode): string {
  if (node.type === "text") return node.value ?? "";
  if (!node.children) return "";
  return node.children.map(textOf).join("");
}

function findTexSource(node: HastNode): string | null {
  if (node.type === "element" && node.tagName === "annotation") {
    const encoding = String(node.properties?.encoding ?? "");
    if (encoding === TEX_ENCODING) {
      const value = textOf(node).trim();
      return value || null;
    }
  }
  for (const child of node.children ?? []) {
    const found = findTexSource(child);
    if (found) return found;
  }
  return null;
}

function errorBadge(): HastNode {
  return {
    type: "element",
    tagName: "span",
    properties: { className: ["dt-math-error-badge"] },
    children: [{ type: "text", value: "公式无法渲染，以下为源码" }],
  };
}

function hasInlineRedCommandError(node: HastNode): boolean {
  if (node.type === "element") {
    const mathcolor = String(node.properties?.mathcolor ?? "").toLowerCase();
    if (mathcolor === "#cc0000") return true;
    const style = String(node.properties?.style ?? "").toLowerCase();
    if (style.includes("#cc0000") || style.includes("rgb(204, 0, 0)")) return true;
  }
  for (const child of node.children ?? []) {
    if (hasInlineRedCommandError(child)) return true;
  }
  return false;
}

function walk(node: HastNode): void {
  if (!node.children) return;
  const next: HastNode[] = [];
  const blockHost =
    node.type === "root" ||
    node.tagName === "blockquote" ||
    node.tagName === "div";
  for (const child of node.children) {
    if (child.type === "element") {
      const classes = classList(child);
      if (classes.includes("katex-error")) {
        // KaTeX replaced the formula with its raw source; annotate it with
        // `dataFallbackTex` + `dataFallbackDisplay` so `RichMarkdownRenderer`
        // can attempt Layer 4 lazy MathJax SVG rescue and calmly degrade to a
        // warm-paper source card (Layer 3) if genuinely invalid.
        const rawTex = textOf(child).trim();
        const isDisplay =
          blockHost || rawTex.includes("\n") || /\\begin\{/.test(rawTex);
        next.push({
          type: "element",
          tagName: "span",
          properties: {
            className: ["dt-math-error"],
            dataFallbackTex: rawTex,
            dataFallbackDisplay: isDisplay ? "true" : "false",
          },
          children: [child, errorBadge()],
        });
        continue;
      }
      // KaTeX with `throwOnError: false` does NOT emit `.katex-error` for
      // unknown commands like `\comm` or `\enclose` — instead it paints them
      // `#cc0000` inside a normal `.katex` / `.katex-display` span. Detect
      // those silent red command errors and hand them to Layer 4 MathJax rescue!
      if (
        (classes.includes("katex-display") || classes.includes("katex")) &&
        hasInlineRedCommandError(child)
      ) {
        const rawTex = findTexSource(child);
        if (rawTex) {
          const isDisplay =
            classes.includes("katex-display") ||
            blockHost ||
            rawTex.includes("\n") ||
            /\\begin\{/.test(rawTex);
          next.push({
            type: "element",
            tagName: "span",
            properties: {
              className: ["dt-math-error"],
              dataFallbackTex: rawTex,
              dataFallbackDisplay: isDisplay ? "true" : "false",
            },
            children: [child, errorBadge()],
          });
          continue;
        }
      }
      const tex = findTexSource(child);
      if (tex) {
        child.properties = { ...(child.properties ?? {}), dataTex: tex };
        if (classes.includes("katex-display")) {
          child.properties.dataMathDisplay = "true";
        }
      }
      walk(child);
    }
    next.push(child);
  }
  node.children = next;
}

export default function rehypeTexSource() {
  return (tree: HastNode) => {
    walk(tree);
  };
}
