/**
 * Lucern Visualizer Kit v2 — Zero-dependency offline microkernel.
 *
 * Pure TypeScript string & helper module (no external imports, no `?raw`,
 * no `will-change`, no Tailwind palette classes, no legacy CJK font names).
 * Activated strictly on opt-in (`data-register` or `data-lucern-kit`).
 */

const OPT_IN_RE =
  /<(?:html|body)\b[^>]*\bdata-(?:register|lucern-kit)(?:\s*=|[\s/>])/i;

const EXT_CDN_HOST_RE =
  /(?:fonts\.googleapis\.com|fonts\.gstatic\.com|cdn\.jsdelivr\.net|unpkg\.com|cdnjs\.cloudflare\.com)/i;

const EXT_CSS_IMPORT_RE =
  /@import\s+(?:url\s*\(\s*)?["']?(?:https?:)?\/\/(?:fonts\.googleapis\.com|fonts\.gstatic\.com|cdn\.jsdelivr\.net|unpkg\.com|cdnjs\.cloudflare\.com)[^"');\r\n]*["']?\s*\)?\s*;?/gi;

const KIT_NAMED_ENTITIES: Record<string, string> = {
  colon: ":",
  tab: "\t",
  newline: "\n",
  apos: "'",
  quot: '"',
  amp: "&",
  sol: "/",
  period: ".",
  plus: "+",
  comma: ",",
  semi: ";",
  equals: "=",
  num: "#",
  quest: "?",
  excl: "!",
  lpar: "(",
  rpar: ")",
  lsqb: "[",
  rsqb: "]",
  lcub: "{",
  rcub: "}",
  lt: "<",
  gt: ">",
  bsol: "\\",
  lowbar: "_",
  hyphen: "-",
  dash: "-",
  ast: "*",
  percnt: "%",
  commat: "@",
  dollar: "$",
};

function decodeKitEntities(raw: string): string {
  return raw
    .replace(/&#(\d+);?/g, (_, dec: string) => {
      const code = Number.parseInt(dec, 10);
      return Number.isFinite(code) && code > 0 && code <= 0x10ffff
        ? String.fromCodePoint(code)
        : "";
    })
    .replace(/&#x([0-9a-f]+);?/gi, (_, hex: string) => {
      const code = Number.parseInt(hex, 16);
      return Number.isFinite(code) && code > 0 && code <= 0x10ffff
        ? String.fromCodePoint(code)
        : "";
    })
    .replace(/&([a-z]+);/gi, (full, name: string) => {
      const key = name.toLowerCase();
      return Object.prototype.hasOwnProperty.call(KIT_NAMED_ENTITIES, key)
        ? KIT_NAMED_ENTITIES[key]
        : full;
    });
}

export function findHtmlCommentEnd(html: string, lt: number): number {
  if (html.startsWith("<!-->", lt)) return lt + 5;
  if (html.startsWith("<!--->", lt)) return lt + 6;
  const searchFrom = lt + 4;
  const endStd = html.indexOf("-->", searchFrom);
  const endBang = html.indexOf("--!>", searchFrom);
  if (endStd === -1 && endBang === -1) return html.length;
  if (endStd === -1) return endBang + 4;
  if (endBang === -1) return endStd + 3;
  return endStd < endBang ? endStd + 3 : endBang + 4;
}

function scanHtmlTagEnd(html: string, start: number): { gt: number; selfClosing: boolean } {
  const n = html.length;
  let i = start + 1;
  if (i < n && html[i] === "/") i += 1;
  // state: 0=tagName, 1=beforeAttrName, 2=attrName, 3=afterAttrName,
  //        4=beforeAttrValue, 5=quotedAttrValue, 6=unquotedAttrValue
  let state = 0;
  let quote = "";
  let slashPending = false;
  while (i < n) {
    const ch = html[i];
    if (state === 0) {
      if (ch === ">") return { gt: i, selfClosing: slashPending };
      if (ch === "/") {
        slashPending = true;
        state = 1;
      } else if (/\s/.test(ch)) {
        slashPending = false;
        state = 1;
      } else {
        slashPending = false;
      }
    } else if (state === 1) {
      if (ch === ">") return { gt: i, selfClosing: slashPending };
      if (ch === "/") {
        slashPending = true;
      } else if (/\s/.test(ch)) {
        slashPending = false;
      } else {
        slashPending = false;
        state = 2;
      }
    } else if (state === 2) {
      if (ch === ">") return { gt: i, selfClosing: slashPending };
      if (ch === "=") {
        slashPending = false;
        state = 4;
      } else if (ch === "/") {
        slashPending = true;
        state = 1;
      } else if (/\s/.test(ch)) {
        slashPending = false;
        state = 3;
      } else {
        slashPending = false;
      }
    } else if (state === 3) {
      if (ch === ">") return { gt: i, selfClosing: slashPending };
      if (ch === "=") {
        slashPending = false;
        state = 4;
      } else if (ch === "/") {
        slashPending = true;
        state = 1;
      } else if (!/\s/.test(ch)) {
        slashPending = false;
        state = 2;
      }
    } else if (state === 4) {
      if (ch === ">") return { gt: i, selfClosing: false };
      if (ch === '"' || ch === "'") {
        quote = ch;
        slashPending = false;
        state = 5;
      } else if (!/\s/.test(ch)) {
        slashPending = false;
        state = 6;
      }
    } else if (state === 5) {
      slashPending = false;
      if (ch === quote) state = 1;
    } else if (state === 6) {
      slashPending = false;
      if (ch === ">") return { gt: i, selfClosing: false };
      if (/\s/.test(ch)) state = 1;
    }
    i += 1;
  }
  return { gt: -1, selfClosing: false };
}

function findTagEnd(html: string, start: number): number {
  return scanHtmlTagEnd(html, start).gt;
}

function findRawTextCloseTag(
  html: string,
  tag: string,
  from: number,
): { bodyEnd: number; closeEnd: number } | null {
  const re = new RegExp(`</${tag}(?=[\\s/>])`, "gi");
  re.lastIndex = from;
  const m = re.exec(html);
  if (!m) return null;
  const { gt } = scanHtmlTagEnd(html, m.index);
  if (gt === -1) return null;
  return { bodyEnd: m.index, closeEnd: gt + 1 };
}

function parseFirstAttrsMap(attrRegion: string): Record<string, string> {
  const attrs: Record<string, string> = Object.create(null);
  let i = 0;
  const n = attrRegion.length;
  while (i < n) {
    while (i < n && (/\s/.test(attrRegion[i]) || attrRegion[i] === "/")) i += 1;
    if (i >= n) break;
    const nameStart = i;
    while (i < n && !/[\s=/>]/.test(attrRegion[i])) i += 1;
    const lowerName = attrRegion.slice(nameStart, i).toLowerCase();
    while (i < n && /\s/.test(attrRegion[i])) i += 1;
    let val = "";
    if (i < n && attrRegion[i] === "=") {
      i += 1;
      while (i < n && /\s/.test(attrRegion[i])) i += 1;
      if (i < n && (attrRegion[i] === '"' || attrRegion[i] === "'")) {
        const q = attrRegion[i];
        const endQ = attrRegion.indexOf(q, i + 1);
        if (endQ !== -1) {
          val = attrRegion.slice(i + 1, endQ);
          i = endQ + 1;
        } else {
          val = attrRegion.slice(i + 1);
          i = n;
        }
      } else {
        const valStart = i;
        while (i < n && !/\s/.test(attrRegion[i])) i += 1;
        val = attrRegion.slice(valStart, i);
      }
    }
    if (lowerName && !Object.prototype.hasOwnProperty.call(attrs, lowerName)) {
      attrs[lowerName] = val;
    }
  }
  return attrs;
}

export const LUCERN_KIT_OFFLINE_CSP =
  '<meta http-equiv="Content-Security-Policy" data-lucern-csp content="default-src \'none\'; script-src \'unsafe-inline\'; style-src \'unsafe-inline\'; img-src data: blob:; font-src data: blob:; connect-src \'none\'; form-action \'none\'; base-uri \'none\';">';

export function hasLucernKitOptIn(html: string): boolean {
  return OPT_IN_RE.test(html || "");
}

export function stripExternalKitAssets(html: string): string {
  const input = html || "";
  const chunks: string[] = [];
  const n = input.length;
  let pos = 0;
  let foreignDepth = 0;
  const tagHeadRe = /^<\/?([A-Za-z][A-Za-z0-9:-]*)/;

  while (pos < n) {
    const lt = input.indexOf("<", pos);
    if (lt === -1) {
      chunks.push(input.slice(pos).replace(EXT_CSS_IMPORT_RE, ""));
      break;
    }
    if (lt > pos) {
      chunks.push(input.slice(pos, lt).replace(EXT_CSS_IMPORT_RE, ""));
    }
    if (input.startsWith("<!--", lt)) {
      const endPos = findHtmlCommentEnd(input, lt);
      chunks.push(input.slice(lt, endPos));
      pos = endPos;
      continue;
    }
    if (input[lt + 1] === "!" || input[lt + 1] === "?") {
      const gt = input.indexOf(">", lt + 2);
      const endPos = gt !== -1 ? gt + 1 : n;
      chunks.push(input.slice(lt, endPos));
      pos = endPos;
      continue;
    }
    const m = tagHeadRe.exec(input.slice(lt, lt + 64));
    if (!m) {
      chunks.push("<");
      pos = lt + 1;
      continue;
    }
    const afterName = lt + m[0].length;
    if (afterName < n && !/\s/.test(input[afterName]) && input[afterName] !== ">" && input[afterName] !== "/") {
      chunks.push("<");
      pos = lt + 1;
      continue;
    }
    const { gt, selfClosing } = scanHtmlTagEnd(input, lt);
    if (gt === -1) {
      chunks.push("<");
      pos = lt + 1;
      continue;
    }

    const isClose = m[0].startsWith("</");
    const tag = m[1].toLowerCase();
    const attrRegion = input.slice(afterName, gt);
    pos = gt + 1;

    if (isClose) {
      if ((tag === "svg" || tag === "math") && foreignDepth > 0) foreignDepth -= 1;
      chunks.push(input.slice(lt, pos));
      continue;
    }

    if (tag === "link") {
      const attrs = parseFirstAttrsMap(attrRegion);
      const href = decodeKitEntities(attrs.href ?? "")
        .replace(/[\u0000-\u0020\u007f]+/g, "");
      if (EXT_CDN_HOST_RE.test(href)) {
        continue;
      }
      chunks.push(input.slice(lt, pos));
      continue;
    }

    if (tag === "script") {
      const attrs = parseFirstAttrsMap(attrRegion);
      const src = decodeKitEntities(attrs.src ?? "")
        .replace(/[\u0000-\u0020\u007f]+/g, "");
      const isExtScript = /^(?:https?:)?\/\//i.test(src);
      if (foreignDepth === 0 || !selfClosing) {
        const closeInfo = findRawTextCloseTag(input, "script", pos);
        const endPos = closeInfo ? closeInfo.closeEnd : n;
        if (!isExtScript) {
          chunks.push(input.slice(lt, endPos));
        }
        pos = endPos;
      } else if (!isExtScript) {
        chunks.push(input.slice(lt, pos));
      }
      continue;
    }

    chunks.push(input.slice(lt, pos));
    if ((tag === "svg" || tag === "math") && !selfClosing) {
      foreignDepth += 1;
      continue;
    }
    if (foreignDepth === 0 && (tag === "style" || tag === "textarea" || tag === "title")) {
      const closeInfo = findRawTextCloseTag(input, tag, pos);
      const bodyEnd = closeInfo ? closeInfo.bodyEnd : n;
      const endPos = closeInfo ? closeInfo.closeEnd : n;
      const rawBody = input.slice(pos, bodyEnd);
      chunks.push(tag === "style" ? rawBody.replace(EXT_CSS_IMPORT_RE, "") : rawBody);
      if (closeInfo) chunks.push(input.slice(bodyEnd, endPos));
      pos = endPos;
    }
  }
  return chunks.join("");
}

const STANDARD_HTML_TAGS = new Set([
  "html", "head", "body", "title", "base", "link", "meta", "style", "script",
  "noscript", "template", "main", "header", "nav", "section", "article", "aside",
  "footer", "h1", "h2", "h3", "h4", "h5", "h6", "p", "hr", "pre", "blockquote",
  "ol", "ul", "li", "dl", "dt", "dd", "figure", "figcaption", "div", "a", "em",
  "strong", "small", "s", "cite", "q", "dfn", "abbr", "ruby", "rt", "rp", "data",
  "time", "code", "var", "samp", "kbd", "sub", "sup", "i", "b", "u", "mark",
  "bdi", "bdo", "span", "br", "wbr", "ins", "del", "picture", "source", "img",
  "iframe", "embed", "object", "param", "video", "audio", "track", "map", "area",
  "table", "caption", "colgroup", "col", "tbody", "thead", "tfoot", "tr", "td",
  "th", "form", "label", "input", "button", "select", "datalist", "optgroup",
  "option", "textarea", "output", "progress", "meter", "fieldset", "legend",
  "details", "summary", "dialog", "menu", "slot", "canvas", "svg", "math",
]);

const RAW_MASK_CONTAINER_SET = new Set([
  "script", "style", "pre", "code", "textarea", "noscript", "svg",
]);

const BLOCK_TAG_SPAN_RE =
  /<\/?(?:p|div|li|ul|ol|tr|td|th|table|h[1-6]|figure|figcaption|section|article|header|footer|main|aside|nav|details|summary|hr|br)(?:\s[^<>$]*)?>/i;
const PAIRED_INLINE_HTML_RE =
  /<([A-Za-z]\w*)(?:\s[^<>$]*)?>[\s\S]*?<\/\1\s*>/;

function isCleanHtmlTagInterior(interior: string): boolean {
  const n = interior.length;
  let i = 0;
  while (i < n) {
    const ch = interior[i];
    if (/\s/.test(ch)) {
      i += 1;
      continue;
    }
    if (ch === "/" && i === n - 1) return true;
    if (!/[A-Za-z_:]/.test(ch)) return false;
    while (i < n && /[A-Za-z0-9_:.-]/.test(interior[i])) i += 1;
    while (i < n && /\s/.test(interior[i])) i += 1;
    if (i < n && interior[i] === "=") {
      i += 1;
      while (i < n && /\s/.test(interior[i])) i += 1;
      if (i >= n) return false;
      const q = interior[i];
      if (q === '"' || q === "'") {
        const endQ = interior.indexOf(q, i + 1);
        if (endQ === -1) return false;
        i = endQ + 1;
      } else {
        const valStart = i;
        while (i < n && !/\s/.test(interior[i])) {
          if ('$\\<"\'`'.includes(interior[i])) return false;
          i += 1;
        }
        if (i === valStart) return false;
      }
    }
  }
  return true;
}

function maskRangePreserveNewlines(chars: string[], start: number, end: number): void {
  for (let k = start; k < end; k++) {
    if (chars[k] !== "\n") chars[k] = " ";
  }
}

function maskNonProseHtml(html: string): string {
  const chars = html.split("");
  const n = html.length;
  let pos = 0;
  const tagStartRe = /^<\/?([A-Za-z][A-Za-z0-9-]*)(?=[\s/>])/;

  while (pos < n) {
    const lt = html.indexOf("<", pos);
    if (lt === -1) break;

    if (html.startsWith("<!--", lt)) {
      const endPos = findHtmlCommentEnd(html, lt);
      maskRangePreserveNewlines(chars, lt, endPos);
      pos = endPos;
      continue;
    }

    const m = tagStartRe.exec(html.slice(lt, lt + 80));
    if (!m) {
      pos = lt + 1;
      continue;
    }

    const isClose = html[lt + 1] === "/";
    const tagName = m[1];
    const lowerTag = tagName.toLowerCase();
    const afterName = lt + m[0].length;

    if (!isClose && RAW_MASK_CONTAINER_SET.has(lowerTag)) {
      const { gt, selfClosing } = scanHtmlTagEnd(html, lt);
      if (gt === -1) {
        pos = afterName;
        continue;
      }
      let endPos = n;
      if (lowerTag === "svg" && selfClosing) {
        endPos = gt + 1;
      } else {
        const closeInfo = findRawTextCloseTag(html, lowerTag, gt + 1);
        if (closeInfo) endPos = closeInfo.closeEnd;
      }
      maskRangePreserveNewlines(chars, lt, endPos);
      pos = endPos;
      continue;
    }

    if (!STANDARD_HTML_TAGS.has(lowerTag) && !tagName.includes("-")) {
      pos = afterName;
      continue;
    }

    const { gt } = scanHtmlTagEnd(html, lt);
    if (gt === -1) {
      pos = afterName;
      continue;
    }
    const interior = html.slice(afterName, gt);
    if (isCleanHtmlTagInterior(interior)) {
      maskRangePreserveNewlines(chars, lt, gt + 1);
      pos = gt + 1;
    } else {
      pos = afterName;
    }
  }

  return chars.join("");
}

function isUnescapedAt(text: string, idx: number): boolean {
  let backslashes = 0;
  let j = idx - 1;
  while (j >= 0 && text[j] === "\\") {
    backslashes += 1;
    j -= 1;
  }
  return backslashes % 2 === 0;
}

/**
 * Frontend defense-in-depth port of backend Rule 1:
 * escape raw `<letter` inside KaTeX/math delimiters to `&lt;` so historical
 * or un-repaired HTML cards do not get truncated by the browser HTML parser.
 */
export function escapeKatexLtInHtml(html: string): string {
  if (!html || !html.includes("<")) return html;
  const masked = maskNonProseHtml(html);
  const n = masked.length;
  const covered = new Uint8Array(n);
  const spans: Array<[number, number]> = [];

  const addSpan = (
    cStart: number,
    cEnd: number,
    fullStart: number,
    fullEnd: number,
  ) => {
    spans.push([cStart, cEnd]);
    for (let k = fullStart; k < fullEnd; k++) covered[k] = 1;
  };

  // 1. $$...$$ (forward scan for unescaped opening and closing $$)
  let pos = 0;
  while (pos < n - 1) {
    if (masked[pos] === "$" && masked[pos + 1] === "$" && isUnescapedAt(masked, pos)) {
      let end = pos + 2;
      let found = -1;
      while (end < n - 1) {
        if (masked[end] === "$" && masked[end + 1] === "$" && isUnescapedAt(masked, end)) {
          found = end;
          break;
        }
        end += 1;
      }
      if (found !== -1) {
        addSpan(pos + 2, found, pos, found + 2);
        pos = found + 2;
        continue;
      }
      pos += 2;
      continue;
    }
    pos += 1;
  }

  // 2. \[...\]
  pos = 0;
  while (pos < n - 1) {
    if (covered[pos] || covered[pos + 1]) {
      pos += 1;
      continue;
    }
    if (masked[pos] === "\\" && masked[pos + 1] === "[" && isUnescapedAt(masked, pos)) {
      let end = pos + 2;
      let found = -1;
      while (end < n - 1) {
        if (covered[end] || covered[end + 1]) break;
        if (masked[end] === "\\" && masked[end + 1] === "]" && isUnescapedAt(masked, end)) {
          found = end;
          break;
        }
        end += 1;
      }
      if (found !== -1) {
        addSpan(pos + 2, found, pos, found + 2);
        pos = found + 2;
        continue;
      }
      pos += 2;
      continue;
    }
    pos += 1;
  }

  // 3. \(...\)
  pos = 0;
  while (pos < n - 1) {
    if (covered[pos] || covered[pos + 1]) {
      pos += 1;
      continue;
    }
    if (masked[pos] === "\\" && masked[pos + 1] === "(" && isUnescapedAt(masked, pos)) {
      let end = pos + 2;
      let found = -1;
      while (end < n - 1) {
        if (covered[end] || covered[end + 1]) break;
        if (masked[end] === "\\" && masked[end + 1] === ")" && isUnescapedAt(masked, end)) {
          found = end;
          break;
        }
        end += 1;
      }
      if (found !== -1) {
        addSpan(pos + 2, found, pos, found + 2);
        pos = found + 2;
        continue;
      }
      pos += 2;
      continue;
    }
    pos += 1;
  }

  let i = 0;
  while (i < n) {
    if (covered[i] || masked[i] !== "$") {
      i += 1;
      continue;
    }
    if (!isUnescapedAt(masked, i) || (i + 1 < n && masked[i + 1] === "$")) {
      i += i + 1 < n && masked[i + 1] === "$" ? 2 : 1;
      continue;
    }
    let j = i + 1;
    let matched = false;
    while (j < n) {
      if (covered[j]) break;
      if (masked[j] === "$" && isUnescapedAt(masked, j)) {
        if (j + 1 < n && masked[j + 1] === "$") break;
        const origBody = html.slice(i + 1, j);
        const maskedBody = masked.slice(i + 1, j);
        if (origBody.includes("\n\n") || BLOCK_TAG_SPAN_RE.test(origBody)) {
          i = j;
          matched = true;
          break;
        }
        const afterChar = j + 1 < n ? masked[j + 1] : "";
        const hasMathOp = /[<>=^_\\]/.test(maskedBody);
        const startsDigitSpace = /^\s*\d[\d.,]*\s+/.test(maskedBody);
        if (/\d/.test(afterChar) || (startsDigitSpace && !hasMathOp)) {
          i = j + 1;
          matched = true;
          break;
        }
        if (PAIRED_INLINE_HTML_RE.test(origBody)) {
          i = j + 1;
          matched = true;
          break;
        }
        addSpan(i + 1, j, i, j + 1);
        i = j + 1;
        matched = true;
        break;
      }
      j += 1;
    }
    if (!matched) i += 1;
  }

  const offsets = new Set<number>();
  for (const [cStart, cEnd] of spans) {
    const seg = masked.slice(cStart, cEnd);
    for (const m of seg.matchAll(/<([A-Za-z])/g)) {
      const rel = m.index ?? 0;
      const abs = cStart + rel;
      if (isUnescapedAt(html, abs)) {
        offsets.add(abs);
      }
    }
  }
  if (offsets.size === 0) return html;
  const sorted = Array.from(offsets).sort((a, b) => a - b);
  let out = "";
  let last = 0;
  for (const off of sorted) {
    out += html.slice(last, off) + "&lt;";
    last = off + 1;
  }
  return out + html.slice(last);
}

export const LUCERN_VIZ_KIT_CSS = `@layer lucern-kit-tokens, lucern-kit-base, lucern-kit-components, lucern-kit-svg;

@layer lucern-kit-tokens {
  :root {
    --lk-t-label: 12px; --lk-t-small: 13px; --lk-t-body: 14.5px;
    --lk-t-h2: 18px; --lk-t-h1: clamp(1.3rem, 3.2vw, 1.85rem);
    --lk-s-1: 4px; --lk-s-2: 8px; --lk-s-3: 12px; --lk-s-4: 16px; --lk-s-5: 20px; --lk-s-6: 28px;
    --lk-r-1: 6px; --lk-r-2: 10px;
    --lk-ease: cubic-bezier(0.2, 0.8, 0.2, 1);
    --lk-fast: 120ms; --lk-med: 200ms; --lk-slow: 280ms;
    --lk-font-body: var(--dt-font-ui, "Geist", "PingFang SC", "HarmonyOS Sans SC", "Noto Sans CJK SC", "Source Han Sans SC", system-ui, sans-serif);
    --lk-font-display: var(--dt-font-serif, "Lora", Georgia, "Source Han Serif SC", "Noto Serif CJK SC", "Songti SC", serif);
    --lk-font-mono: var(--dt-font-mono, ui-monospace, "Cascadia Code", "JetBrains Mono", SFMono-Regular, Menlo, Consolas, monospace);
    --bg: var(--dt-bg, #f7f5f0); --surface: var(--dt-surface, #ffffff);
    --border: var(--dt-border, #e3ddd1); --border-bright: var(--dt-border-strong, #8a8175);
    --text: var(--dt-fg, #1e1b18); --text-2: var(--dt-fg-2, #4c463f); --text-dim: var(--dt-muted, #6e665d);
    --accent: var(--dt-accent, #a84b18); --accent-dim: var(--dt-accent-dim, #f3e7dc);
    --on-accent: var(--dt-on-accent, #ffffff);
    --ok: var(--dt-ok, #1e6f43); --warn: var(--dt-warn, #9a5700);
    --risk: var(--dt-risk, #b83227); --info: var(--dt-info, #1e4e79);
    --node-top: var(--surface); --lift: rgb(30 27 24 / 0.10); --halo: 22%;
    --stage: radial-gradient(circle at 1px 1px, color-mix(in srgb, var(--text) 9%, transparent) 1px, transparent 1.5px) 0 0 / 20px 20px;
  }
  :root[data-dt-theme-mode="dark"] {
    --node-top: color-mix(in srgb, var(--text) 7%, var(--surface));
    --lift: rgb(0 0 0 / 0.42); --halo: 32%;
  }
  :root[data-register="blueprint"] {
    --bg: color-mix(in srgb, var(--dt-info, #1e4e79) 5%, var(--dt-bg, #f7f5f0));
    --accent: var(--dt-info, #1e4e79);
    --accent-dim: color-mix(in srgb, var(--dt-info, #1e4e79) 14%, var(--dt-surface, #ffffff));
    --lk-font-display: var(--lk-font-body); --lk-r-2: 4px;
    --stage: linear-gradient(color-mix(in srgb, var(--border) 55%, transparent) 1px, transparent 1px) 0 0 / 24px 24px,
             linear-gradient(90deg, color-mix(in srgb, var(--border) 55%, transparent) 1px, transparent 1px) 0 0 / 24px 24px;
  }
  :root[data-register="instrument"] {
    --lk-font-display: var(--lk-font-body);
    font-variant-numeric: tabular-nums;
  }
  :root[data-register="editorial"] {
    --lk-t-h1: clamp(1.45rem, 3.8vw, 2.15rem);
  }
}

@layer lucern-kit-base {
  html { font-size: 16px; max-width: 100%; overflow-x: clip; }
  *, *::before, *::after { box-sizing: border-box; }
  body {
    margin: 0; height: auto; max-width: 100%; overflow-x: clip;
    background: var(--bg); color: var(--text);
    font: 400 var(--lk-t-body)/1.65 var(--lk-font-body);
    -webkit-font-smoothing: antialiased;
  }
  main { max-width: 58rem; margin: 0 auto; padding: clamp(12px, 3vw, 24px); display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--lk-s-5); }
  section, figure, header { min-width: 0; margin: 0; }
  h1 { margin: 0 0 var(--lk-s-2); font: 600 var(--lk-t-h1)/1.2 var(--lk-font-display); letter-spacing: -0.02em; }
  h2 { margin: 0 0 var(--lk-s-3); font: 600 var(--lk-t-h2)/1.3 var(--lk-font-display); }
  p { margin: 0 0 var(--lk-s-3); max-width: 68ch; }
  p:last-child { margin-bottom: 0; }
  :focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  .frame, .ve-table, pre, .katex-display { max-width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; overscroll-behavior-x: contain; }
}

@layer lucern-kit-components {
  .frame { background: var(--stage), var(--surface); border: 1px solid var(--border); border-radius: var(--lk-r-2); padding: var(--lk-s-4); }
  figcaption { margin-top: var(--lk-s-2); font-size: var(--lk-t-small); color: var(--text-2); max-width: 68ch; }
  .fig-n { font: 600 var(--lk-t-label) var(--lk-font-mono); color: var(--text); margin-right: var(--lk-s-2); font-variant-numeric: tabular-nums; }
  .ve-ref, [data-ref]:not(svg):not(g):not(path):not(rect):not(circle):not(line):not(polygon):not(text) {
    text-decoration: underline dotted var(--border-bright) 1px; text-underline-offset: 0.22em;
    border-radius: 3px; cursor: pointer; transition: background-color var(--lk-fast) var(--lk-ease);
  }
  [data-ref].is-lit:not(svg):not(g):not(path):not(rect):not(circle):not(line):not(polygon):not(text) {
    background: var(--accent-dim); text-decoration-color: var(--accent);
  }
  svg [data-ref] { cursor: pointer; transition: opacity var(--lk-med) var(--lk-ease); }
  svg.has-lit path[data-ref]:not(.is-lit), svg.has-lit g[data-ref]:not(.is-lit) .sh, svg.has-lit :is(rect,circle,line,polygon)[data-ref]:not(.is-lit) { opacity: 0.26; }
  svg.has-lit g[data-ref]:not(.is-lit) text, svg.has-lit text[data-ref]:not(.is-lit) { fill: var(--text-dim); }
  svg .is-lit.ve-n .sh, svg .is-lit.ve-e, svg :is(path,line,rect,circle).is-lit { stroke: var(--accent); }
  .ve-steps.lk-ready [data-s] { transition: opacity var(--lk-slow) var(--lk-ease), stroke-dashoffset var(--lk-slow) var(--lk-ease); }
  .ve-steps.lk-ready [data-s]:not(.on) { opacity: 0.16; }
  .ve-steps.lk-ready g[data-s]:not(.on) text, .ve-steps.lk-ready text[data-s]:not(.on) { opacity: 0; }
  .ve-steps.lk-ready path[pathLength][data-s]:not([stroke-dasharray]) { stroke-dasharray: 1; stroke-dashoffset: 1; }
  .ve-steps.lk-ready path[pathLength][data-s].on { stroke-dashoffset: 0; }
  .ve-steps.lk-ready .ve-n.now > .sh { stroke: var(--accent); }
  .ve-steps.lk-ready:not(.is-full) .ve-e.now { stroke: var(--accent); stroke-width: 2.75; }
  .ve-steps.lk-ready .ve-at:not(.now) { opacity: 0; pointer-events: none; }
  .ve-steps.lk-ready .ve-vals > *:not(.lk-val-active) { opacity: 0; pointer-events: none; }
  .ve-steps.lk-ready .ve-vals > * { transition: none; }
  .ve-tok { fill: var(--accent); visibility: hidden; }
  @supports (offset-path: path('M0 0')) {
    .ve-steps.lk-ready:not(.is-still) .ve-tok.now.lk-tok-ok {
      visibility: visible; animation: lk-ve-run var(--dur, 900ms) ease-in-out var(--d, 0ms) both;
    }
  }
  @keyframes lk-ve-run { from { offset-distance: 0%; opacity: 0; } 12%, 78% { opacity: 1; } to { offset-distance: 100%; opacity: 0; } }
  .ve-player { display: grid; grid-template-columns: auto auto minmax(0, 1fr) auto auto; align-items: center; gap: var(--lk-s-2); margin-top: var(--lk-s-3); }
  .ve-cap { grid-column: 1 / -1; list-style: none; padding: 0; margin: 0 0 var(--lk-s-1); min-height: 2.6em; font-size: var(--lk-t-small); }
  .ve-cap li::before { content: attr(data-n); font: 600 var(--lk-t-label) var(--lk-font-mono); color: var(--accent); margin-right: var(--lk-s-2); font-variant-numeric: tabular-nums; }
  .ve-player button { font: 500 var(--lk-t-label) var(--lk-font-mono); color: var(--text); background: var(--surface); border: 1px solid var(--border-bright); border-radius: var(--lk-r-1); padding: 6px 10px; cursor: pointer; }
  .ve-player button:hover, .ve-player button:focus-visible { border-color: var(--accent); }
  .ve-player input[type="range"] { accent-color: var(--accent); min-width: 0; width: 100%; }
  .ve-dim :is(path, line) { fill: none; stroke: var(--text-dim); stroke-width: 1; }
  .ve-dim .ext { stroke: var(--border-bright); } .ve-dim .ln { stroke: var(--text-dim); }
  .ve-dim text { fill: var(--text); font: 500 13px var(--lk-font-mono); text-anchor: middle; font-variant-numeric: tabular-nums; }
  .ve-dim.is-key .ln { stroke: var(--accent); } .ve-dim.is-key text { fill: var(--accent); }
  @media (prefers-reduced-motion: reduce) {
    .ve-steps [data-s], .ve-steps .ve-at, [data-ref], svg [data-ref], .ve-n .sh, .ve-player button { transition: none !important; animation: none !important; }
    .ve-tok { display: none !important; }
  }
  @media (prefers-reduced-transparency: reduce) {
    .frame { background: var(--surface); }
    [data-ref].is-lit:not(svg):not(g):not(path):not(rect):not(circle):not(line):not(polygon):not(text) { outline: 1px solid var(--accent); }
  }
  @media (pointer: coarse) { .ve-player button { min-height: 44px; min-width: 44px; } }
  @media (forced-colors: active) {
    .frame { background: Canvas; border-color: CanvasText; }
    .ve-n .sh { fill: Canvas; stroke: CanvasText; filter: none; }
    .ve-n.is-key .sh, .ve-e.is-hot, svg .is-lit { stroke: Highlight; }
    .ve-n text, .ve-dim text, .ve-el { fill: CanvasText; }
    :focus-visible { outline: 2px solid Highlight; outline-offset: 2px; }
  }
  @media print {
    .ve-player button, .ve-player input { display: none; }
    .frame { overflow: visible; background: #ffffff; }
    .ve-steps [data-s]:not(.on), .ve-steps g[data-s]:not(.on) text, .ve-steps text[data-s]:not(.on) { opacity: 1; }
    .ve-steps .ve-at:not(.now), .ve-tok { display: none; }
    .ve-steps path[pathLength][data-s]:not([stroke-dasharray]) { stroke-dashoffset: 0; }
  }
}

@layer lucern-kit-svg {
  .ve-svg { width: 100%; height: auto; display: block; font: 500 15px var(--lk-font-body); }
  .ve-n .sh { fill: url(#ve-node); stroke: var(--border-bright); stroke-width: 1.5; filter: drop-shadow(0 5px 12px var(--lift)); transition: stroke var(--lk-fast) var(--lk-ease), opacity var(--lk-med) var(--lk-ease); }
  .ve-n.is-key .sh { fill: color-mix(in srgb, var(--accent) 11%, var(--surface)); stroke: var(--accent); stroke-width: 2; filter: drop-shadow(0 0 14px color-mix(in srgb, var(--accent) var(--halo), transparent)); }
  .ve-n text, .ve-co text, .ve-x { text-anchor: middle; dominant-baseline: central; }
  .ve-n text { fill: var(--text); font-weight: 600; }
  .ve-n .sub, .ve-tag, .ve-axis-t { fill: var(--text-dim); font: 500 13px var(--lk-font-mono); }
  .ve-e { fill: none; stroke: var(--text-dim); stroke-width: 1.75; marker-end: url(#ve-ah); }
  .ve-e.is-hot { stroke: var(--accent); stroke-width: 2.75; }
  .ve-el { fill: var(--text-dim); font: 500 13px var(--lk-font-mono); text-anchor: middle; paint-order: stroke; stroke: var(--surface); stroke-width: 5px; stroke-linejoin: round; }
  .ve-co circle { fill: var(--surface); stroke: var(--accent); stroke-width: 1.75; }
  .ve-co text { fill: var(--accent); font: 600 13px var(--lk-font-mono); }
  .ve-co.now circle { fill: var(--accent); } .ve-co.now text { fill: var(--on-accent); }
  svg text.t, svg text.th { font-size: 14px; fill: var(--text); dominant-baseline: central; }
  svg text.th { font-weight: 500; }
  svg text.ts { font-size: 12px; fill: var(--text-dim); dominant-baseline: central; }
  svg .box { fill: var(--dt-secondary, #f1ede4); stroke: var(--border); stroke-width: 0.5; }
  svg .arr { stroke: var(--text-dim); stroke-width: 1.5; fill: none; }
  svg .leader { stroke: var(--text-dim); stroke-width: 0.5; stroke-dasharray: 3 3; fill: none; }
  svg .c-gray   { --c-fill: #f1efe8; --c-stroke: #5f5e5a; --c-text: #2c2c2a; }
  svg .c-blue   { --c-fill: #e6f1fb; --c-stroke: #185fa5; --c-text: #0c447c; }
  svg .c-teal   { --c-fill: #e1f5ee; --c-stroke: #0f6e56; --c-text: #085041; }
  svg .c-coral  { --c-fill: #faece7; --c-stroke: #993c1d; --c-text: #712b13; }
  svg .c-pink   { --c-fill: #fbeaf0; --c-stroke: #993556; --c-text: #72243e; }
  svg .c-purple { --c-fill: #eeedfe; --c-stroke: #534ab7; --c-text: #3c3489; }
  svg .c-green  { --c-fill: #eaf3de; --c-stroke: #3b6d11; --c-text: #27500a; }
  svg .c-amber  { --c-fill: #faeeda; --c-stroke: #854f0b; --c-text: #633806; }
  svg .c-red    { --c-fill: #fcebeb; --c-stroke: #a32d2d; --c-text: #791f1f; }
  :root[data-dt-theme-mode="dark"] svg .c-gray   { --c-fill: #444441; --c-stroke: #b4b2a9; --c-text: #d3d1c7; }
  :root[data-dt-theme-mode="dark"] svg .c-blue   { --c-fill: #0c447c; --c-stroke: #85b7eb; --c-text: #b5d4f4; }
  :root[data-dt-theme-mode="dark"] svg .c-teal   { --c-fill: #085041; --c-stroke: #5dcaa5; --c-text: #9fe1cb; }
  :root[data-dt-theme-mode="dark"] svg .c-coral  { --c-fill: #712b13; --c-stroke: #f0997b; --c-text: #f5c4b3; }
  :root[data-dt-theme-mode="dark"] svg .c-pink   { --c-fill: #72243e; --c-stroke: #ed93b1; --c-text: #f4c0d1; }
  :root[data-dt-theme-mode="dark"] svg .c-purple { --c-fill: #3c3489; --c-stroke: #afa9ec; --c-text: #cecbf6; }
  :root[data-dt-theme-mode="dark"] svg .c-green  { --c-fill: #27500a; --c-stroke: #97c459; --c-text: #c0dd97; }
  :root[data-dt-theme-mode="dark"] svg .c-amber  { --c-fill: #633806; --c-stroke: #ef9f27; --c-text: #fac775; }
  :root[data-dt-theme-mode="dark"] svg .c-red    { --c-fill: #791f1f; --c-stroke: #f09595; --c-text: #f7c1c1; }
  svg :is(.c-gray,.c-blue,.c-teal,.c-coral,.c-pink,.c-purple,.c-green,.c-amber,.c-red) > :is(rect,circle,ellipse,polygon),
  svg :is(rect,circle,ellipse,polygon):is(.c-gray,.c-blue,.c-teal,.c-coral,.c-pink,.c-purple,.c-green,.c-amber,.c-red) {
    fill: var(--c-fill); stroke: var(--c-stroke);
  }
  svg :is(.c-gray,.c-blue,.c-teal,.c-coral,.c-pink,.c-purple,.c-green,.c-amber,.c-red) text {
    fill: var(--c-text);
  }
}`;

const KIT_DEF_ITEMS: Array<[string, string]> = [
  [
    "ve-ah",
    '<marker id="ve-ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M1 1.5L9 5L1 8.5Z" fill="context-stroke"/></marker>',
  ],
  [
    "ve-node",
    '<linearGradient id="ve-node" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="var(--node-top)"/><stop offset="100%" stop-color="var(--surface)"/></linearGradient>',
  ],
  [
    "ve-w-on",
    '<pattern id="ve-w-on" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill="var(--accent)"/><line x1="0" y1="0" x2="0" y2="6" stroke="var(--surface)" stroke-width="1.5" opacity=".45"/></pattern>',
  ],
  [
    "ve-w-off",
    '<pattern id="ve-w-off" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)"><rect width="6" height="6" fill="var(--border)"/><line x1="0" y1="0" x2="0" y2="6" stroke="var(--surface)" stroke-width="1.5" opacity=".55"/></pattern>',
  ],
];

export const LUCERN_VIZ_KIT_DEFS_SVG =
  '<svg data-lucern-defs width="0" height="0" aria-hidden="true" style="position:absolute;top:0;left:0;pointer-events:none;overflow:hidden"><defs>' +
  KIT_DEF_ITEMS.map(([, markup]) => markup).join("") +
  "</defs></svg>";

export function dedupeKitDefsSvg(html: string): string {
  const missing = KIT_DEF_ITEMS.filter(
    ([id]) => !new RegExp(`\\bid\\s*=\\s*["']?${id}["'\\s/>]`, "i").test(html),
  );
  if (missing.length === 0) return "";
  return (
    '<svg data-lucern-defs width="0" height="0" aria-hidden="true" style="position:absolute;top:0;left:0;pointer-events:none;overflow:hidden"><defs>' +
    missing.map(([, markup]) => markup).join("") +
    "</defs></svg>"
  );
}

export const LUCERN_VIZ_KIT_JS = `(function () {
  if (window.__lucernVizKitBooted) return;
  window.__lucernVizKitBooted = true;
  var VALID_REGS = { paper: 1, blueprint: 1, instrument: 1, editorial: 1 };
  var reduced = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  var isZh = /^zh\\b/i.test(document.documentElement.lang || "");
  var L = isZh
    ? { prev: "上一步", next: "下一步", play: "播放", pause: "暂停", reset: "重置", step: "步骤", fig: "图 " }
    : { prev: "Prev", next: "Next", play: "Play", pause: "Pause", reset: "Reset", step: "Step", fig: "Fig. " };

  function normalizeRegister() {
    var root = document.documentElement, body = document.body;
    var reg = (root.getAttribute("data-register") || (body && body.getAttribute("data-register")) || "").trim().toLowerCase();
    root.setAttribute("data-register", VALID_REGS[reg] ? reg : "paper");
  }

  function numberFigures() {
    var map = Object.create(null), n = 0;
    document.querySelectorAll("figure").forEach(function (fig) {
      var badge = fig.querySelector("figcaption .fig-n");
      if (!badge) return;
      var txt = (badge.textContent || "").trim();
      if (txt && !/^(?:fig\\.?|图)\\s*\\d*$/i.test(txt)) return;
      n += 1;
      var label = L.fig + n;
      badge.textContent = label;
      if (fig.id) map[fig.id] = label;
    });
    document.querySelectorAll('a[href^="#"]').forEach(function (a) {
      var id = (a.getAttribute("href") || "").slice(1);
      if (!map[id] || a.children.length) return;
      var t = (a.textContent || "").trim();
      if (!t || /^(?:fig\\.?|图)\\s*\\d*$/i.test(t)) a.textContent = map[id];
    });
  }

  function splitKeys(raw) {
    return String(raw || "").trim().split(/[\\s,]+/).filter(Boolean);
  }

  function initCrossRefs() {
    var counts = Object.create(null);
    document.querySelectorAll("[data-ref]").forEach(function (el) {
      splitKeys(el.getAttribute("data-ref")).forEach(function (k) { counts[k] = (counts[k] || 0) + 1; });
      if (!(el instanceof SVGElement) && !/^(A|BUTTON|INPUT|SELECT|TEXTAREA)$/.test(el.tagName) && !el.hasAttribute("tabindex")) {
        el.setAttribute("tabindex", "0");
      }
    });
    var locked = null;
    function setLit(keys) {
      var active = Object.create(null), valid = 0;
      keys.forEach(function (k) { if ((counts[k] || 0) >= 2) { active[k] = 1; valid += 1; } });
      document.querySelectorAll("[data-ref]").forEach(function (el) {
        var hit = valid > 0 && splitKeys(el.getAttribute("data-ref")).some(function (k) { return active[k]; });
        el.classList.toggle("is-lit", hit);
      });
      document.querySelectorAll("svg").forEach(function (svg) {
        svg.classList.toggle("has-lit", valid > 0 && !!svg.querySelector("[data-ref].is-lit"));
      });
    }
    document.addEventListener("pointerover", function (e) {
      if (locked) return;
      var el = e.target && e.target.closest ? e.target.closest("[data-ref]") : null;
      if (el) setLit(splitKeys(el.getAttribute("data-ref")));
    });
    document.addEventListener("pointerout", function (e) {
      if (locked) return;
      var el = e.target && e.target.closest ? e.target.closest("[data-ref]") : null;
      if (el && !el.contains(e.relatedTarget)) setLit([]);
    });
    document.addEventListener("focusin", function (e) {
      var el = e.target && e.target.closest ? e.target.closest("[data-ref]") : null;
      if (el) setLit(splitKeys(el.getAttribute("data-ref")));
    });
    document.addEventListener("focusout", function () { if (!locked) setLit([]); });
    document.addEventListener("click", function (e) {
      var el = e.target && e.target.closest ? e.target.closest("[data-ref]") : null;
      if (!el) {
        if (e.target && e.target.closest && e.target.closest(".ve-player")) return;
        locked = null; setLit([]); return;
      }
      var keys = splitKeys(el.getAttribute("data-ref")), sig = keys.join(" ");
      locked = locked === sig ? null : sig;
      setLit(locked ? keys : []);
    });
  }

  function parseSteps(raw) {
    var out = [], s = String(raw || "").trim();
    if (!s) return out;
    s.split(/[\\s,;]+/).forEach(function (tok) {
      var range = tok.match(/^(\\d+)-(\\d+)$/);
      if (range) {
        var a = +range[1], b = +range[2];
        for (var i = Math.min(a, b); i <= Math.min(Math.max(a, b), 64); i++) out.push(i);
        return;
      }
      var m = tok.match(/(\\d+)/);
      if (m) out.push(+m[1]);
    });
    return out;
  }

  function initSteppers() {
    document.querySelectorAll(".ve-steps").forEach(function (fig) {
      var items = Array.prototype.slice.call(fig.querySelectorAll("[data-s]"));
      var parsed = items.map(function (el) { return { el: el, steps: parseSteps(el.getAttribute("data-s")) }; });
      var capLis = Array.prototype.slice.call(fig.querySelectorAll(".ve-cap > li"));
      var maxS = 0;
      parsed.forEach(function (p) { p.steps.forEach(function (v) { if (v > maxS) maxS = v; }); });
      var total = Math.max(capLis.length, maxS);
      if (total <= 0) {
        parsed.forEach(function (p) { p.el.classList.add("on"); });
        return;
      }
      var rawStart = parseInt(fig.getAttribute("data-start") || "", 10);
      var startStep = !reduced && isFinite(rawStart) && rawStart >= 1 ? Math.min(total, rawStart) : total;
      var player = fig.querySelector(".ve-player");
      if (!player) {
        player = document.createElement("div");
        player.className = "ve-player";
        var cap = fig.querySelector(".ve-cap");
        if (cap) player.appendChild(cap);
        fig.appendChild(player);
      }
      if (!player.querySelector("[data-go]")) {
        var mk = function (go, label) {
          var b = document.createElement("button");
          b.type = "button"; b.setAttribute("data-go", go); b.setAttribute("aria-label", label);
          b.textContent = label; return b;
        };
        var rng = document.createElement("input");
        rng.type = "range"; rng.min = "1"; rng.max = String(total); rng.value = String(startStep);
        rng.setAttribute("aria-label", L.step);
        player.appendChild(mk("prev", L.prev));
        player.appendChild(mk("play", L.play));
        player.appendChild(rng);
        player.appendChild(mk("next", L.next));
        player.appendChild(mk("reset", L.reset));
      }
      capLis.forEach(function (li, i) { if (!li.getAttribute("data-n")) li.setAttribute("data-n", (i + 1) + "/" + total); });
      var toks = Array.prototype.slice.call(fig.querySelectorAll(".ve-tok"));
      toks.forEach(function (tok) {
        var op = "";
        try { op = window.getComputedStyle(tok).offsetPath || ""; } catch (_) {}
        if (!reduced && op && op !== "none" && /^path\\(/i.test(op)) tok.classList.add("lk-tok-ok");
      });
      var valsGroups = Array.prototype.slice.call(fig.querySelectorAll(".ve-vals"));
      var cur = startStep, timer = 0;
      var rangeEl = player.querySelector('input[type="range"]');
      var playBtn = player.querySelector('[data-go="play"]');
      function stop() {
        if (timer) { clearInterval(timer); timer = 0; }
        if (playBtn) playBtn.textContent = L.play;
      }
      function show(step, still) {
        cur = Math.max(1, Math.min(total, step));
        fig.classList.toggle("is-still", !!(still || reduced));
        fig.classList.toggle("is-full", cur === total);
        parsed.forEach(function (p) {
          var isAlways = p.steps.indexOf(0) !== -1;
          var minS = p.steps.length ? Math.min.apply(null, p.steps) : 0;
          var isOn = isAlways || !p.steps.length || minS <= cur;
          var isNow = p.steps.indexOf(cur) !== -1;
          p.el.classList.toggle("on", isOn);
          if (p.el.classList.contains("ve-tok") && isNow && p.el.classList.contains("now")) {
            p.el.classList.remove("now");
            void p.el.getBoundingClientRect();
          }
          p.el.classList.toggle("now", isNow);
        });
        valsGroups.forEach(function (g) {
          var ch = Array.prototype.slice.call(g.children), best = null, bestS = -1, anyValid = false;
          ch.forEach(function (c) {
            var all = parseSteps(c.getAttribute("data-s"));
            if (all.length) anyValid = true;
            var ss = all.filter(function (v) { return v <= cur; });
            if (ss.length) {
              var m = Math.max.apply(null, ss);
              if (m >= bestS) { bestS = m; best = c; }
            }
          });
          if (!best && !anyValid && ch.length) best = ch[ch.length - 1];
          ch.forEach(function (c) { c.classList.toggle("lk-val-active", c === best); });
        });
        capLis.forEach(function (li, i) { li.hidden = (i + 1) !== cur; });
        if (rangeEl) rangeEl.value = String(cur);
      }
      player.addEventListener("click", function (e) {
        var b = e.target && e.target.closest ? e.target.closest("[data-go]") : null;
        if (!b) return;
        var go = b.getAttribute("data-go");
        if (go === "prev") { stop(); show(cur - 1, false); }
        else if (go === "next") { stop(); show(cur + 1, false); }
        else if (go === "reset") { stop(); show(1, false); }
        else if (go === "play") {
          if (timer) { stop(); return; }
          if (cur >= total) show(1, false);
          if (playBtn) playBtn.textContent = L.pause;
          timer = setInterval(function () { if (cur >= total) { stop(); } else { show(cur + 1, false); } }, 1400);
        }
      });
      if (rangeEl) rangeEl.addEventListener("input", function () { stop(); show(+rangeEl.value, false); });
      fig.addEventListener("keydown", function (e) {
        if (e.isComposing || e.keyCode === 229) return;
        if (e.key === "ArrowLeft") { e.preventDefault(); stop(); show(cur - 1, false); }
        else if (e.key === "ArrowRight") { e.preventDefault(); stop(); show(cur + 1, false); }
        else if (e.key === "Home") { e.preventDefault(); stop(); show(1, false); }
        else if (e.key === "End") { e.preventDefault(); stop(); show(total, false); }
      });
      fig.classList.add("lk-ready");
      show(startStep, true);
    });
  }

  function applyNarrowSvgFloor() {
    document.querySelectorAll(".frame svg.ve-svg[viewBox]").forEach(function (svg) {
      var parts = (svg.getAttribute("viewBox") || "").trim().split(/[\\s,]+/);
      var w = parseFloat(parts[2]);
      if (w > 520) svg.style.minWidth = Math.min(w, Math.ceil((w * 11) / 14)) + "px";
    });
  }

  function boot() { normalizeRegister(); numberFigures(); initCrossRefs(); initSteppers(); applyNarrowSvgFloor(); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot, { once: true });
  else boot();
})();`;

export const KIT_MAX_HTML_BYTES = 65_536;

export function generateKitNonce(): string {
  const bytes = new Uint8Array(16);
  globalThis.crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export function getUtf8ByteLength(html: string): number {
  if (!html) return 0;
  return new TextEncoder().encode(html).length;
}

function escapeHtmlAttr(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function stripExistingNonceMetaTags(html: string): string {
  const n = html.length;
  const chunks: string[] = [];
  let pos = 0;

  while (pos < n) {
    const lt = html.indexOf("<", pos);
    if (lt === -1) {
      chunks.push(html.slice(pos));
      break;
    }
    if (lt > pos) {
      chunks.push(html.slice(pos, lt));
    }
    if (html.startsWith("<!--", lt)) {
      const endPos = findHtmlCommentEnd(html, lt);
      chunks.push(html.slice(lt, endPos));
      pos = endPos;
      continue;
    }
    if (html[lt + 1] === "!" || html[lt + 1] === "?") {
      const gt = html.indexOf(">", lt + 2);
      const endPos = gt !== -1 ? gt + 1 : n;
      chunks.push(html.slice(lt, endPos));
      pos = endPos;
      continue;
    }
    const { gt, selfClosing } = scanHtmlTagEnd(html, lt);
    if (gt === -1) {
      chunks.push("<");
      pos = lt + 1;
      continue;
    }
    const tagMatch = /^<\/?([A-Za-z][A-Za-z0-9:-]*)(?=[\s/>])/.exec(
      html.slice(lt, lt + 64),
    );
    if (!tagMatch) {
      chunks.push(html.slice(lt, gt + 1));
      pos = gt + 1;
      continue;
    }
    const isClose = tagMatch[0].startsWith("</");
    const tag = tagMatch[1].toLowerCase();
    const tagEnd = gt + 1;

    if (!isClose && (tag === "script" || tag === "style" || tag === "textarea" || tag === "title")) {
      if (!selfClosing || tag === "script") {
        const closeInfo = findRawTextCloseTag(html, tag, tagEnd);
        const endPos = closeInfo ? closeInfo.closeEnd : n;
        chunks.push(html.slice(lt, endPos));
        pos = endPos;
        continue;
      }
    }

    if (!isClose && tag === "meta") {
      const attrRegion = html.slice(lt + tagMatch[0].length, gt);
      const attrs = parseFirstAttrsMap(attrRegion);
      const nameVal = decodeKitEntities(attrs.name ?? "").trim().toLowerCase();
      if (nameVal === "lucern-kit-nonce") {
        pos = tagEnd;
        continue;
      }
    }

    chunks.push(html.slice(lt, tagEnd));
    pos = tagEnd;
  }

  return chunks.join("");
}

function hasLucernCspMeta(html: string): boolean {
  const n = html.length;
  let pos = 0;
  while (pos < n) {
    const lt = html.indexOf("<", pos);
    if (lt === -1) break;
    if (html.startsWith("<!--", lt)) {
      pos = findHtmlCommentEnd(html, lt);
      continue;
    }
    const { gt, selfClosing } = scanHtmlTagEnd(html, lt);
    if (gt === -1) {
      pos = lt + 1;
      continue;
    }
    const tagMatch = /^<\/?([A-Za-z][A-Za-z0-9:-]*)(?=[\s/>])/.exec(
      html.slice(lt, lt + 64),
    );
    const tagEnd = gt + 1;
    if (tagMatch) {
      const isClose = tagMatch[0].startsWith("</");
      const tag = tagMatch[1].toLowerCase();
      if (!isClose && (tag === "script" || tag === "style" || tag === "textarea" || tag === "title")) {
        if (!selfClosing || tag === "script") {
          const closeInfo = findRawTextCloseTag(html, tag, tagEnd);
          pos = closeInfo ? closeInfo.closeEnd : n;
          continue;
        }
      }
      if (!isClose && tag === "meta") {
        const attrRegion = html.slice(lt + tagMatch[0].length, gt);
        const attrs = parseFirstAttrsMap(attrRegion);
        if (Object.prototype.hasOwnProperty.call(attrs, "data-lucern-csp")) {
          return true;
        }
      }
    }
    pos = tagEnd;
  }
  return false;
}

function findFirstTopLevelOpenTag(
  html: string,
  targetTag: string,
): { start: number; end: number } | null {
  const n = html.length;
  let pos = 0;
  while (pos < n) {
    const lt = html.indexOf("<", pos);
    if (lt === -1) break;
    if (html.startsWith("<!--", lt)) {
      pos = findHtmlCommentEnd(html, lt);
      continue;
    }
    if (html[lt + 1] === "!" || html[lt + 1] === "?") {
      const gt = html.indexOf(">", lt + 2);
      pos = gt !== -1 ? gt + 1 : n;
      continue;
    }
    const { gt, selfClosing } = scanHtmlTagEnd(html, lt);
    if (gt === -1) {
      pos = lt + 1;
      continue;
    }
    const tagMatch = /^<\/?([A-Za-z][A-Za-z0-9:-]*)(?=[\s/>])/.exec(
      html.slice(lt, lt + 64),
    );
    const tagEnd = gt + 1;
    if (tagMatch) {
      const isClose = tagMatch[0].startsWith("</");
      const tag = tagMatch[1].toLowerCase();
      if (!isClose && tag === targetTag) {
        return { start: lt, end: tagEnd };
      }
      if (!isClose && (tag === "script" || tag === "style" || tag === "textarea" || tag === "title")) {
        if (!selfClosing || tag === "script") {
          const closeInfo = findRawTextCloseTag(html, tag, tagEnd);
          pos = closeInfo ? closeInfo.closeEnd : n;
          continue;
        }
      }
    }
    pos = tagEnd;
  }
  return null;
}

export interface SandboxedKitSrcDocOptions {
  initialTheme?: "light" | "dark";
  kitId?: string;
}

export function buildSandboxedKitSrcDoc(
  rawHtml: string,
  frameNonce: string,
  options?: SandboxedKitSrcDocOptions,
): string {
  const trimmed = (rawHtml || "").trim();
  if (!trimmed) return "";

  const cleanHtml = stripExistingNonceMetaTags(trimmed);
  const safeNonce = escapeHtmlAttr((frameNonce || "").trim());
  const nonceMeta = `<meta name="lucern-kit-nonce" content="${safeNonce}">`;
  const injectedHeadChunk = hasLucernCspMeta(cleanHtml)
    ? nonceMeta
    : `${nonceMeta}\n${LUCERN_KIT_OFFLINE_CSP}`;

  const themeAttr = options?.initialTheme
    ? ` data-theme="${escapeHtmlAttr(options.initialTheme)}"`
    : "";
  const kitIdAttr = options?.kitId
    ? ` data-kit-id="${escapeHtmlAttr(options.kitId)}"`
    : "";

  const htmlTag = findFirstTopLevelOpenTag(cleanHtml, "html");
  if (htmlTag) {
    const origHtmlTag = cleanHtml.slice(htmlTag.start, htmlTag.end);
    let attrs = origHtmlTag.slice(5, -1);
    if (options?.initialTheme) {
      attrs = attrs.replace(
        /\sdata-theme\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)/gi,
        "",
      );
    }
    if (options?.kitId) {
      attrs = attrs.replace(
        /\sdata-kit-id\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)/gi,
        "",
      );
    }
    const nextHtmlTag = `<html${attrs}${themeAttr}${kitIdAttr}>`;
    const withHtmlTag =
      cleanHtml.slice(0, htmlTag.start) +
      nextHtmlTag +
      cleanHtml.slice(htmlTag.end);

    const headTag = findFirstTopLevelOpenTag(withHtmlTag, "head");
    if (headTag) {
      return (
        withHtmlTag.slice(0, headTag.end) +
        `\n${injectedHeadChunk}` +
        withHtmlTag.slice(headTag.end)
      );
    }

    const updatedHtmlTag = findFirstTopLevelOpenTag(withHtmlTag, "html");
    const insertAt = updatedHtmlTag ? updatedHtmlTag.end : 0;
    return (
      withHtmlTag.slice(0, insertAt) +
      `<head><meta charset="UTF-8">\n${injectedHeadChunk}</head>` +
      withHtmlTag.slice(insertAt)
    );
  }

  return `<!doctype html><html lang="zh-CN"${themeAttr}${kitIdAttr}><head><meta charset="UTF-8">\n${injectedHeadChunk}</head><body>${cleanHtml}</body></html>`;
}

export function isDesktopViewport(): boolean {
  return typeof window !== "undefined" && window.innerWidth >= 1024;
}

export interface TierSGeometrySessionLike {
  visualizer_template_id?: string | null;
  atlas_kc_id?: string | null;
  subject_id?: string | null;
  unit_id?: string | null;
}

const TIER_S_TEMPLATE_PREFIXES = [
  "math_geom_",
  "math_angle_",
  "math_cong_",
  "math_circle_",
  "hmath_conic_",
  "hmath_space_vec_3d",
  "phys_mag_boundary_circle",
  "chem_vsepr_crystal_cell",
  "ucalc_riemann_rev_3d",
  "ucalc_space_surface_quadric",
  "linalg_transform_det",
  "linalg_quad_conic_axes",
];

const TIER_S_EXACT_TEMPLATES = new Set(["math_geom_frustum"]);

const TIER_S_UNIT_IDS = new Set([
  // h_math: u04..u07, u09..u11, u13
  "h_math.u04",
  "h_math.u05",
  "h_math.u06",
  "h_math.u07",
  "h_math.u09",
  "h_math.u10",
  "h_math.u11",
  "h_math.u13",
  // j_math: u02, u03, u06, u08..u13
  "j_math.u02",
  "j_math.u03",
  "j_math.u06",
  "j_math.u08",
  "j_math.u09",
  "j_math.u10",
  "j_math.u11",
  "j_math.u12",
  "j_math.u13",
  // h_phys: u10
  "h_phys.u10",
  // h_chem: u09..u11
  "h_chem.u09",
  "h_chem.u10",
  "h_chem.u11",
]);

export function isTierSGeometryOrSpatial(
  session: TierSGeometrySessionLike | null | undefined,
): boolean {
  if (!session) return false;
  const templateId = (session.visualizer_template_id ?? "").trim().toLowerCase();
  if (
    templateId &&
    (TIER_S_EXACT_TEMPLATES.has(templateId) ||
      TIER_S_TEMPLATE_PREFIXES.some((prefix) => templateId.startsWith(prefix)))
  ) {
    return true;
  }

  const subjectId = (session.subject_id ?? "").trim().toLowerCase();
  const unitId = (session.unit_id ?? "").trim().toLowerCase();
  const kcId = (session.atlas_kc_id ?? "").trim().toLowerCase();

  let fullUnitId = "";
  if (unitId.includes(".")) {
    fullUnitId = unitId.split(".").slice(0, 2).join(".");
  } else if (subjectId && unitId) {
    fullUnitId = `${subjectId}.${unitId}`;
  } else if (kcId.includes(".")) {
    fullUnitId = kcId.split(".").slice(0, 2).join(".");
  }

  return Boolean(fullUnitId && TIER_S_UNIT_IDS.has(fullUnitId));
}
