/**
 * Strict HAST (rehype AST) HTML sanitizer executed immediately after `rehype-raw`
 * and BEFORE `rehype-katex` so KaTeX-generated MathML/spans remain untouched.
 *
 * Replaces regex-only HTML sanitization with AST-level allowlist enforcement,
 * eliminating HTML5 parser differentials (quoted `>`, slash separators, entity tricks).
 */

type HastNode = {
  type?: string;
  tagName?: string;
  properties?: Record<string, unknown>;
  children?: HastNode[];
};

const ALLOWED_TAGS = new Set([
  "a",
  "abbr",
  "b",
  "blockquote",
  "br",
  "caption",
  "cite",
  "code",
  "col",
  "colgroup",
  "dd",
  "del",
  "details",
  "dfn",
  "div",
  "dl",
  "dt",
  "em",
  "figcaption",
  "figure",
  "h1",
  "h2",
  "h3",
  "h4",
  "h5",
  "h6",
  "hr",
  "i",
  "img",
  "ins",
  "kbd",
  "li",
  "mark",
  "ol",
  "p",
  "pre",
  "q",
  "rp",
  "rt",
  "ruby",
  "s",
  "samp",
  "small",
  "span",
  "strong",
  "sub",
  "summary",
  "sup",
  "table",
  "tbody",
  "td",
  "tfoot",
  "th",
  "thead",
  "time",
  "tr",
  "u",
  "ul",
  "var",
  "wbr",
]);

const DROP_SUBTREE_TAGS = new Set([
  "script",
  "style",
  "iframe",
  "object",
  "embed",
  "applet",
  "svg",
  "math",
  "form",
  "input",
  "button",
  "textarea",
  "select",
  "option",
  "meta",
  "link",
  "base",
  "template",
  "noscript",
  "audio",
  "video",
  "source",
]);

const ALLOWED_ATTRS = new Set([
  "href",
  "src",
  "alt",
  "title",
  "className",
  "class",
  "id",
  "colSpan",
  "colspan",
  "rowSpan",
  "rowspan",
  "align",
  "dir",
  "lang",
  "open",
  "start",
  "type",
  "width",
  "height",
  "target",
  "rel",
  "ariaLabel",
  "ariaHidden",
  "role",
]);

const URL_ATTRS = new Set(["href", "src"]);

function isSafeUrlValue(raw: unknown, attrName: string): boolean {
  const text = String(raw ?? "").trim();
  if (!text) return true;
  // Strip ASCII control chars & whitespace before scheme inspection (HTML5 URL parsing rule).
  const normalized = text.replace(/[\u0000-\u0020]+/g, "").toLowerCase();
  if (
    normalized.startsWith("javascript:") ||
    normalized.startsWith("vbscript:") ||
    normalized.startsWith("file:")
  ) {
    return false;
  }
  if (normalized.startsWith("data:")) {
    if (attrName === "src") {
      return /^data:image\/(?:png|jpeg|jpg|gif|webp);base64,/i.test(normalized);
    }
    return false;
  }
  return true;
}

function sanitizeProperties(props: Record<string, unknown> | undefined): Record<string, unknown> {
  if (!props || typeof props !== "object") return {};
  const clean: Record<string, unknown> = {};
  for (const [key, val] of Object.entries(props)) {
    const lower = key.toLowerCase();
    // Never permit event handlers or inline CSS/srcdoc injection vectors.
    if (lower.startsWith("on") || lower === "style" || lower === "srcdoc" || lower === "formaction") {
      continue;
    }
    const isDataAttr = lower.startsWith("data-") || key.startsWith("data");
    if (!ALLOWED_ATTRS.has(key) && !ALLOWED_ATTRS.has(lower) && !isDataAttr) {
      continue;
    }
    if (URL_ATTRS.has(lower) && !isSafeUrlValue(val, lower)) {
      continue;
    }
    clean[key] = val;
  }
  return clean;
}

function sanitizeChildren(children: HastNode[] | undefined): HastNode[] {
  if (!Array.isArray(children)) return [];
  const out: HastNode[] = [];
  for (const child of children) {
    if (!child || typeof child !== "object") continue;
    if (child.type === "raw" || child.type === "comment") {
      continue;
    }
    if (child.type === "element") {
      const tag = String(child.tagName || "").toLowerCase();
      if (DROP_SUBTREE_TAGS.has(tag)) {
        continue;
      }
      if (!ALLOWED_TAGS.has(tag)) {
        // Unknown non-dangerous tag: unwrap its sanitized text/inline children.
        out.push(...sanitizeChildren(child.children));
        continue;
      }
      const nextProps = sanitizeProperties(child.properties);
      if (tag === "a" && nextProps.target === "_blank") {
        nextProps.rel = "noopener noreferrer";
      }
      out.push({
        ...child,
        tagName: tag,
        properties: nextProps,
        children: sanitizeChildren(child.children),
      });
      continue;
    }
    if (Array.isArray(child.children)) {
      out.push({ ...child, children: sanitizeChildren(child.children) });
    } else {
      out.push(child);
    }
  }
  return out;
}

export function rehypeSafeHtml() {
  return (tree: HastNode) => {
    if (tree && Array.isArray(tree.children)) {
      tree.children = sanitizeChildren(tree.children);
    }
  };
}
