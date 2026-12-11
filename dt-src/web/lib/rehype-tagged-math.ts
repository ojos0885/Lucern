/**
 * Runs on parsed math AST nodes right before `rehype-katex`:
 *
 * 1. Promotes inline formulas carrying `\tag{...}` or `\label{...}` to
 *    `math-display` (KaTeX requires display mode for equation numbers).
 * 2. Strips `\label{key}` before KaTeX runs (KaTeX throws on `\label`) and
 *    inserts an adjacent `<span id="dt-eq-..." class="dt-eq-anchor" />` so
 *    `\eqref{key}` links can smoothly jump to the equation.
 * 3. Normalizes legacy LaTeX environments (`eqnarray`, `flalign`, `multline`,
 *    `\mbox`, `\nonumber`, `\notag`) into KaTeX-compatible equivalents.
 */
import { normalizeExtendedLatex } from "./katex-config";
import { equationAnchorId, extractEquationLabel } from "./math-equation-refs";

type MathNode = {
  type: string;
  tagName?: string;
  value?: string;
  properties?: Record<string, unknown>;
  children?: MathNode[];
};

const EXTENDED_LATEX_RE =
  /\\(?:begin|end)\s*\{\s*(?:eqnarray|flalign|multline|[A-Za-z]+\*?)\s*\}|\\mbox\s*\{|\\(?:nonumber|notag)\b|\\(?:frac|dfrac|tfrac|sqrt|mathrm|mathbf|mathbb|mathcal|mathfrak|mathscr|boldsymbol|hat|tilde|bar|vec|overline|underline|text|operatorname)\s+\{|\\left\s*\\\{|\\right\s*\\\}|[\d})A-Za-z](?<!\\)%/;
const DISPLAY_ONLY_ENV_RE =
  /\\begin\{(?:align|alignedat|alignat|equation|gather|multline|flalign|eqnarray)\*?\}/;

function textOf(node: MathNode): string {
  return node.type === "text" ? node.value ?? "" : (node.children ?? []).map(textOf).join("");
}

function replaceText(node: MathNode, nextText: string): void {
  if (node.type === "text") {
    node.value = nextText;
    return;
  }
  node.children = [{ type: "text", value: nextText }];
}

export function hasEquationTag(tex: string): boolean {
  // `\\tag` and a comment mentioning \tag are not equation tags.
  const tokens: readonly string[] = tex.match(/\\(?:[a-zA-Z]+|[^\r\n])|%[^\r\n]*/g) ?? [];
  return tokens.includes("\\tag");
}

function anchorNode(id: string): MathNode {
  return {
    type: "element",
    tagName: "span",
    properties: {
      id,
      className: ["dt-eq-anchor"],
      ariaHidden: "true",
    },
    children: [],
  };
}

export default function rehypeTaggedMath() {
  function visit(node: MathNode, parent?: MathNode, grandparent?: MathNode): void {
    const classes = node.properties?.className;
    const isMathNode =
      Array.isArray(classes) &&
      (classes.includes("math-inline") || classes.includes("math-display"));

    if (isMathNode) {
      const raw = textOf(node);
      const { label, stripped } = extractEquationLabel(raw);
      let nextTex = stripped;
      if (EXTENDED_LATEX_RE.test(nextTex)) {
        nextTex = normalizeExtendedLatex(nextTex);
      }
      if (nextTex !== raw) {
        replaceText(node, nextTex);
      }

      if (
        classes.includes("math-inline") &&
        (hasEquationTag(nextTex) || Boolean(label) || DISPLAY_ONLY_ENV_RE.test(nextTex))
      ) {
        node.properties = {
          ...node.properties,
          className: classes.map((name) => (name === "math-inline" ? "math-display" : name)),
        };
      }

      if (label) {
        const eqId = equationAnchorId(label);
        // For `<pre><code class="language-math math-display">`, `rehype-katex`
        // replaces the `<pre>` inside `grandparent`; otherwise it replaces `node`
        // inside `parent`. Insert the anchor right before whichever node gets replaced.
        const isPreWrapped =
          node.tagName === "code" &&
          parent?.type === "element" &&
          parent.tagName === "pre" &&
          Array.isArray(grandparent?.children);
        const host = isPreWrapped ? grandparent : parent;
        const target = isPreWrapped ? parent : node;
        if (host?.children && target) {
          const idx = host.children.indexOf(target);
          if (idx >= 0) {
            const prev = host.children[idx - 1];
            if (prev?.properties?.id !== eqId) {
              host.children.splice(idx, 0, anchorNode(eqId));
            }
          }
        }
      }
    }

    if (!node.children) return;
    // Iterate over a shallow snapshot so inserting an anchor sibling never skips nodes.
    for (const child of [...node.children]) {
      visit(child, node, parent);
    }
  }

  // Keep arity === 1 so `unified` treats this transformer as synchronous
  // (a 3-arg transformer is interpreted as `(tree, file, next)` async callback).
  return function transform(tree: MathNode): void {
    visit(tree);
  };
}
