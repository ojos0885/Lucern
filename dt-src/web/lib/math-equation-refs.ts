/**
 * Lightweight document-level equation auto-numbering & cross-reference support
 * (`\label{eq:...}` + `\eqref{eq:...}` / `\ref{eq:...}`) for KaTeX documents.
 *
 * KaTeX supports `\tag{...}` on individual display equations but does not number
 * equations across a whole document or resolve `\eqref`. This preprocessor runs
 * strictly on render (leaving saved Markdown/LaTeX source untouched):
 *
 * 1. Walks math regions outside fenced code blocks and inline code spans.
 * 2. Records every `\label{key}` inside math, assigning sequential numbers
 *    (1, 2, 3...) or reusing an explicit `\tag{...}` if already present.
 * 3. Injects `\tag{n}` into labeled equations (while preserving `\label{key}`
 *    for `rehypeTaggedMath` to turn into a clean DOM anchor `id="dt-eq-..."`
 *    and strip before KaTeX runs).
 * 4. Rewrites prose `\eqref{key}` into clickable Markdown hash links
 *    `[(n)](#dt-eq-...)` (and `\ref{key}` when `key` matches a math label).
 */

export function equationAnchorId(label: string): string {
  const slug = label
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return `dt-eq-${slug || "eq"}`;
}

const LABEL_RE = /\\label\{([^{}]+)\}/;
const TAG_RE = /\\tag\*?\{([^{}]+)\}/;

export function extractEquationLabel(tex: string): {
  label: string | null;
  stripped: string;
} {
  const match = LABEL_RE.exec(tex);
  if (!match) return { label: null, stripped: tex };
  const label = match[1].trim();
  const stripped = tex.replace(/\\label\{[^{}]+\}/g, "");
  return { label: label || null, stripped };
}

interface TextSegment {
  kind: "code" | "math" | "prose";
  raw: string;
}

/**
 * Split Markdown into code (fences + inline code spans), math (`$$...$$`,
 * `\[...\]`, `\begin{equation}...\end{equation}`, `\begin{align}...\end{align}`),
 * and prose segments without altering code examples.
 */
function splitSegments(markdown: string): TextSegment[] {
  const segments: TextSegment[] = [];
  const tokenRe =
    /(```[\s\S]*?```|~~~[\s\S]*?~~~|`[^`\n]+`|\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\begin\{(?:equation|align|gather)\*?\}[\s\S]+?\\end\{(?:equation|align|gather)\*?\})/g;
  let last = 0;
  let match: RegExpExecArray | null;
  while ((match = tokenRe.exec(markdown)) !== null) {
    if (match.index > last) {
      segments.push({ kind: "prose", raw: markdown.slice(last, match.index) });
    }
    const token = match[0];
    if (token.startsWith("```") || token.startsWith("~~~") || token.startsWith("`")) {
      segments.push({ kind: "code", raw: token });
    } else {
      segments.push({ kind: "math", raw: token });
    }
    last = match.index + token.length;
  }
  if (last < markdown.length) {
    segments.push({ kind: "prose", raw: markdown.slice(last) });
  }
  return segments;
}

/**
 * Resolve `\label{...}` and `\eqref{...}` across a Markdown document while
 * leaving code blocks untouched and preserving clean LaTeX for KaTeX.
 */
export function resolveDocumentEquationRefs(markdown: string): string {
  if (!markdown || (!markdown.includes("\\label{") && !markdown.includes("\\eqref{"))) {
    return markdown;
  }

  const segments = splitSegments(markdown);
  const labelNumbers = new Map<string, string>();
  let nextNum = 1;

  // Pass 1: discover all math labels and ensure each labeled equation carries a `\tag{n}`.
  const numberedSegments = segments.map((seg): TextSegment => {
    if (seg.kind !== "math" || !seg.raw.includes("\\label{")) return seg;

    const labelMatch = LABEL_RE.exec(seg.raw);
    if (!labelMatch) return seg;
    const labelKey = labelMatch[1].trim();
    if (!labelKey) return seg;

    const existingTag = TAG_RE.exec(seg.raw);
    const num = existingTag ? existingTag[1].trim() : String(nextNum++);
    if (!labelNumbers.has(labelKey)) {
      labelNumbers.set(labelKey, num);
    }

    // Inject `\tag{n}` right beside `\label{key}` so KaTeX renders the equation
    // number cleanly once `rehypeTaggedMath` strips `\label{key}` into an anchor id.
    let updated = existingTag
      ? seg.raw
      : seg.raw.replace(LABEL_RE, `\\label{${labelKey}}\\tag{${num}}`);
    // Bare `\begin{equation}...\end{equation}` outside `$$` or `\[` needs `$$`
    // fences so `remark-math` parses it as a display math node.
    if (updated.startsWith("\\begin{")) {
      updated = `$$\n${updated}\n$$`;
    }
    return { kind: "math", raw: updated };
  });

  if (labelNumbers.size === 0) return markdown;

  // Pass 2: turn prose `\eqref{key}` (and `\ref{key}` when matching an equation label)
  // into clickable in-document links pointing to `#dt-eq-<slug>`.
  return numberedSegments
    .map((seg) => {
      if (seg.kind !== "prose") return seg.raw;
      return seg.raw
        .replace(/\\eqref\{([^{}]+)\}/g, (full, rawKey: string) => {
          const key = rawKey.trim();
          const num = labelNumbers.get(key);
          if (!num) return full;
          return `[(${num})](#${equationAnchorId(key)})`;
        })
        .replace(/\\ref\{([^{}]+)\}/g, (full, rawKey: string) => {
          const key = rawKey.trim();
          const num = labelNumbers.get(key);
          if (!num) return full;
          return `[${num}](#${equationAnchorId(key)})`;
        });
    })
    .join("");
}
