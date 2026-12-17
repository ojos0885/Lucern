/**
 * Helpers for rendering AI-generated HTML inside a sandboxed `<iframe>`:
 * - {@link injectKaTeX} ensures the page can render `$...$` / `$$...$$`
 *   even if the model didn't include KaTeX itself.
 * - {@link sanitizeIframeHtml} strips navigation escapes while leaving
 *   interactive scripts isolated by the caller's sandboxed iframe.
 *
 * These were originally written for the (now-deprecated) Guided Learning
 * page; the visualize capability now reuses them for `render_mode=html`.
 */

import { apiFetch } from "@/shared/api/client";
import spec from "../../shared/academic-latex-spec.json";
import {
  dedupeKitDefsSvg,
  escapeKatexLtInHtml,
  findHtmlCommentEnd,
  hasLucernKitOptIn,
  LUCERN_KIT_OFFLINE_CSP,
  LUCERN_VIZ_KIT_CSS,
  LUCERN_VIZ_KIT_JS,
  stripExternalKitAssets,
} from "./viz-kit";

let mathHead: Promise<string> | undefined;

export function loadIframeMathHead(): Promise<string> {
  if (!mathHead) {
    mathHead = apiFetch("/katex/iframe-head.html", { credentials: "same-origin", skipAuthRedirect: true })
      .then(response => {
        if (!response.ok) throw new Error("Local math assets unavailable");
        return response.text();
      })
      .then(head => {
        if (!head.startsWith("<style data-dt-katex>")) throw new Error("Invalid local math assets");
        return head;
      })
      .catch(error => {
        mathHead = undefined;
        throw error;
      });
  }
  return mathHead;
}

const SERIALIZED_IFRAME_MACROS = JSON.stringify(spec.katex_macros).replace(
  /<\//g,
  "<\\/",
);

const KATEX_INIT_SCRIPT =
  "<script data-katex-init>" +
  `document.addEventListener("DOMContentLoaded",function(){var t=0,i=setInterval(function(){if(typeof renderMathInElement==="function"){clearInterval(i);try{renderMathInElement(document.body,{delimiters:[{left:"$$",right:"$$",display:true},{left:"$",right:"$",display:false},{left:"\\\\(",right:"\\\\)",display:false},{left:"\\\\[",right:"\\\\]",display:true}],throwOnError:false,strict:"ignore",trust:false,macros:Object.assign({},${SERIALIZED_IFRAME_MACROS})})}catch(e){console.error("[KaTeX] Error:",e)}}else if(++t>50){clearInterval(i);console.warn("[KaTeX] Timeout")}},100)});` +
  "<" +
  "/script>";

const NON_KIT_SANDBOX_CSP =
  '<meta http-equiv="Content-Security-Policy" data-dt-sandbox-csp content="default-src \'none\'; script-src \'unsafe-inline\'; style-src \'unsafe-inline\'; img-src data: blob:; font-src data: blob:; connect-src \'none\'; form-action \'none\'; base-uri \'none\';">';

const HTML_RAW_TEXT_TAGS = new Set(["script", "style", "textarea", "title"]);
const DANGEROUS_URI_ATTRS = new Set(["href", "src", "formaction", "action", "xlink:href"]);
const NAMED_HTML_ENTITIES: Record<string, string> = {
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

function scanIframeHtmlTagEnd(html: string, start: number): { gt: number; selfClosing: boolean } {
  const n = html.length;
  let i = start + 1;
  if (i < n && html[i] === "/") i += 1;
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

function findRawTextCloseTag(
  html: string,
  tag: string,
  from: number,
): { bodyEnd: number; closeEnd: number } | null {
  const re = new RegExp(`</${tag}(?=[\\s/>])`, "gi");
  re.lastIndex = from;
  const m = re.exec(html);
  if (!m) return null;
  const { gt } = scanIframeHtmlTagEnd(html, m.index);
  if (gt === -1) return null;
  return { bodyEnd: m.index, closeEnd: gt + 1 };
}

function maskRangePreserveNewlines(chars: string[], start: number, end: number): void {
  for (let k = start; k < end; k++) {
    if (chars[k] !== "\n") chars[k] = " ";
  }
}

function maskQuotedAttrValues(chars: string[], html: string, start: number, gt: number): void {
  let state = 1;
  let quote = "";
  for (let k = start; k < gt; k++) {
    const ch = html[k];
    if (state === 1) {
      if (!/\s/.test(ch) && ch !== "/") state = 2;
    } else if (state === 2) {
      if (ch === "=") state = 4;
      else if (ch === "/") state = 1;
      else if (/\s/.test(ch)) state = 3;
    } else if (state === 3) {
      if (ch === "=") state = 4;
      else if (ch === "/") state = 1;
      else if (!/\s/.test(ch)) state = 2;
    } else if (state === 4) {
      if (ch === '"' || ch === "'") {
        quote = ch;
        state = 5;
      } else if (!/\s/.test(ch)) {
        state = 6;
      }
    } else if (state === 5) {
      if (ch === quote) state = 1;
      else if (chars[k] !== "\n") chars[k] = " ";
    } else if (state === 6) {
      if (/\s/.test(ch)) state = 1;
    }
  }
}

/**
 * Replace HTML comments (`<!--...-->`), raw-text bodies (`<script>`, `<style>`,
 * `<textarea>`, `<title>` outside SVG/MathML), and optionally quoted attribute
 * values with equal-length spaces so tag searches never match inside literals.
 */
function maskHtmlForTagSearch(html: string, maskAttrValues = true): string {
  const n = html.length;
  const chars = html.split("");
  let pos = 0;
  let foreignDepth = 0;
  const tagHeadRe = /^<\/?([A-Za-z][A-Za-z0-9:-]*)/;

  while (pos < n) {
    const lt = html.indexOf("<", pos);
    if (lt === -1) break;
    if (html.startsWith("<!--", lt)) {
      const endPos = findHtmlCommentEnd(html, lt);
      maskRangePreserveNewlines(chars, lt, endPos);
      pos = endPos;
      continue;
    }
    if (html[lt + 1] === "!" || html[lt + 1] === "?") {
      const gt = html.indexOf(">", lt + 2);
      pos = gt !== -1 ? gt + 1 : n;
      continue;
    }
    const m = tagHeadRe.exec(html.slice(lt, lt + 64));
    if (!m) {
      pos = lt + 1;
      continue;
    }
    const afterName = lt + m[0].length;
    if (afterName < n && !/\s/.test(html[afterName]) && html[afterName] !== ">" && html[afterName] !== "/") {
      pos = lt + 1;
      continue;
    }
    const { gt, selfClosing } = scanIframeHtmlTagEnd(html, lt);
    if (gt === -1) {
      pos = lt + 1;
      continue;
    }

    if (maskAttrValues) {
      maskQuotedAttrValues(chars, html, afterName, gt);
    }

    const isClose = m[0].startsWith("</");
    const tag = m[1].toLowerCase();
    pos = gt + 1;

    if (isClose) {
      if ((tag === "svg" || tag === "math") && foreignDepth > 0) foreignDepth -= 1;
      continue;
    }
    if ((tag === "svg" || tag === "math") && !selfClosing) {
      foreignDepth += 1;
      continue;
    }
    if (foreignDepth === 0 && HTML_RAW_TEXT_TAGS.has(tag)) {
      const closeInfo = findRawTextCloseTag(html, tag, pos);
      if (closeInfo) {
        maskRangePreserveNewlines(chars, pos, closeInfo.bodyEnd);
        pos = closeInfo.closeEnd;
      } else {
        maskRangePreserveNewlines(chars, pos, n);
        pos = n;
      }
    }
  }
  return chars.join("");
}

function findLastRegexIndex(haystack: string, re: RegExp): number {
  const flags = re.flags.includes("g") ? re.flags : re.flags + "g";
  const globalRe = new RegExp(re.source, flags);
  let lastIdx = -1;
  let m: RegExpExecArray | null;
  while ((m = globalRe.exec(haystack)) !== null) {
    lastIdx = m.index;
  }
  return lastIdx;
}

const EXTERNAL_KATEX_SCRIPT_SRC_RE =
  /\/(?:katex|auto-render)(?:\.min)?\.js(?:[?#]|$)/i;
const EXTERNAL_KATEX_LINK_HREF_RE = /\/katex(?:\.min)?\.css(?:[?#]|$)/i;

/**
 * Walk real HTML elements while skipping comments, raw-text bodies (`<script>`,
 * `<style>`, `<textarea>`, `<title>`), and quoted attribute values so literal
 * markup in scripts/styles/attributes is never altered and `>` inside a quoted
 * attribute never truncates a tag boundary.
 */
function stripHtmlElements(
  html: string,
  shouldStrip: (
    tag: string,
    attrs: Record<string, string>,
    rawBody: string | null,
  ) => boolean,
): string {
  const n = html.length;
  const chunks: string[] = [];
  let pos = 0;
  let foreignDepth = 0;
  const tagHeadRe = /^<\/?([A-Za-z][A-Za-z0-9:-]*)/;

  while (pos < n) {
    const lt = html.indexOf("<", pos);
    if (lt === -1) {
      chunks.push(html.slice(pos));
      break;
    }
    if (lt > pos) chunks.push(html.slice(pos, lt));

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

    const m = tagHeadRe.exec(html.slice(lt, lt + 64));
    if (!m) {
      chunks.push("<");
      pos = lt + 1;
      continue;
    }
    const afterName = lt + m[0].length;
    if (
      afterName < n &&
      !/\s/.test(html[afterName]) &&
      html[afterName] !== ">" &&
      html[afterName] !== "/"
    ) {
      chunks.push("<");
      pos = lt + 1;
      continue;
    }
    const { gt, selfClosing } = scanIframeHtmlTagEnd(html, lt);
    if (gt === -1) {
      chunks.push("<");
      pos = lt + 1;
      continue;
    }

    const isClose = m[0].startsWith("</");
    const tag = m[1].toLowerCase();
    const attrRegion = html.slice(afterName, gt);
    const tagEnd = gt + 1;

    if (isClose) {
      if ((tag === "svg" || tag === "math") && foreignDepth > 0) foreignDepth -= 1;
      chunks.push(html.slice(lt, tagEnd));
      pos = tagEnd;
      continue;
    }

    if ((tag === "svg" || tag === "math") && !selfClosing) {
      foreignDepth += 1;
      chunks.push(html.slice(lt, tagEnd));
      pos = tagEnd;
      continue;
    }

    if (foreignDepth === 0 && HTML_RAW_TEXT_TAGS.has(tag)) {
      const closeInfo = findRawTextCloseTag(html, tag, tagEnd);
      const attrs = parseTagAttrsMap(attrRegion);
      const rawBody = closeInfo ? html.slice(tagEnd, closeInfo.bodyEnd) : null;
      const elemEnd = closeInfo ? closeInfo.closeEnd : n;
      if (closeInfo && shouldStrip(tag, attrs, rawBody)) {
        pos = elemEnd;
        continue;
      }
      chunks.push(html.slice(lt, elemEnd));
      pos = elemEnd;
      continue;
    }

    const attrs = parseTagAttrsMap(attrRegion);
    if (shouldStrip(tag, attrs, null)) {
      pos = tagEnd;
      continue;
    }
    chunks.push(html.slice(lt, tagEnd));
    pos = tagEnd;
  }

  return chunks.join("");
}

function hasMetaTagByName(html: string, targetName: string): boolean {
  let found = false;
  const target = targetName.toLowerCase();
  stripHtmlElements(html, (tag, attrs) => {
    if (
      !found &&
      tag === "meta" &&
      decodeNumericEntities(attrs.name ?? "").trim().toLowerCase() === target
    ) {
      found = true;
    }
    return false;
  });
  return found;
}

/** Install the local runtime in the document head, including in old authored widgets. */
export function injectKaTeX(source: string, localHead: string): string {
  const html = stripHtmlElements(source, (tag, attrs, rawBody) => {
    if (tag === "script" && rawBody !== null && !/\S/.test(rawBody)) {
      const src = decodeNumericEntities(attrs.src ?? "").trim();
      return EXTERNAL_KATEX_SCRIPT_SRC_RE.test(src);
    }
    if (tag === "link") {
      const href = decodeNumericEntities(attrs.href ?? "").trim();
      return EXTERNAL_KATEX_LINK_HREF_RE.test(href);
    }
    return false;
  });
  if (!localHead) return html;
  const math = localHead + "\n" + KATEX_INIT_SCRIPT;
  const masked = maskHtmlForTagSearch(html, true);
  const headCloseM = /<\/head\s*>/i.exec(masked);
  if (headCloseM) {
    return html.slice(0, headCloseM.index) + math + "\n</head>" + html.slice(headCloseM.index + headCloseM[0].length);
  }
  const headOpenM = /<head\b[^>]*>/i.exec(masked);
  if (headOpenM) {
    const insertAt = headOpenM.index + headOpenM[0].length;
    return html.slice(0, insertAt) + "\n" + math + html.slice(insertAt);
  }
  const htmlOpenM = /<html\b[^>]*>/i.exec(masked);
  if (htmlOpenM) {
    const insertAt = htmlOpenM.index + htmlOpenM[0].length;
    return (
      html.slice(0, insertAt) +
      '\n<head>\n  <meta charset="UTF-8">\n  <meta name="viewport" content="width=device-width, initial-scale=1.0">\n' +
      math +
      "\n</head>" +
      html.slice(insertAt)
    );
  }

  return (
    '<!DOCTYPE html>\n<html lang="en">\n<head>\n  <meta charset="UTF-8">\n  <meta name="viewport" content="width=device-width, initial-scale=1.0">\n' +
    math +
    "\n</head>\n<body>\n" +
    html +
    "\n</body>\n</html>"
  );
}

function decodeNumericEntities(raw: string): string {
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
      return Object.prototype.hasOwnProperty.call(NAMED_HTML_ENTITIES, key)
        ? NAMED_HTML_ENTITIES[key]
        : full;
    });
}

function isDangerousUri(rawValue: string): boolean {
  const decoded = decodeNumericEntities(rawValue || "")
    .replace(/[\u0000-\u0020\u007f]+/g, "")
    .toLowerCase();
  return (
    decoded.startsWith("javascript:") ||
    decoded.startsWith("vbscript:") ||
    decoded.startsWith("data:text/html")
  );
}

function parseTagAttrsMap(attrRegion: string): Record<string, string> {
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

function sanitizeTagAttrRegion(attrRegion: string): string {
  let out = "";
  let i = 0;
  const n = attrRegion.length;
  while (i < n) {
    const sepStart = i;
    while (i < n && (/\s/.test(attrRegion[i]) || attrRegion[i] === "/")) i += 1;
    const sep = attrRegion.slice(sepStart, i);
    if (i >= n) {
      out += sep;
      break;
    }
    const nameStart = i;
    while (i < n && !/[\s=/>]/.test(attrRegion[i])) i += 1;
    const rawName = attrRegion.slice(nameStart, i);
    const lowerName = rawName.toLowerCase();
    const wsStart = i;
    while (i < n && /\s/.test(attrRegion[i])) i += 1;
    const wsAfterName = attrRegion.slice(wsStart, i);

    let hasEq = false;
    let eqPart = "";
    let val = "";
    if (i < n && attrRegion[i] === "=") {
      hasEq = true;
      const eqStart = i;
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
      eqPart = attrRegion.slice(eqStart, i);
    }

    if (hasEq && DANGEROUS_URI_ATTRS.has(lowerName) && isDangerousUri(val)) {
      if (sep.includes("/") && i < n) out += " ";
      continue;
    }
    if (hasEq && lowerName === "target") {
      const normTarget = decodeNumericEntities(val).trim().toLowerCase();
      if (normTarget === "_top" || normTarget === "_parent") {
        out += (sep.includes("/") ? " " : sep || " ") + 'target="_self"';
        continue;
      }
    }
    out += sep + rawName + wsAfterName + eqPart;
  }
  return out;
}

/**
 * Defense-in-depth on top of `sandbox="allow-scripts"` (without
 * `allow-same-origin`): strip dangerous URI schemes (quoted, unquoted, or
 * entity-obfuscated), rewrite `_top`/`_parent` targets, strip `<meta refresh>`
 * and `<base>`, and (in Kit mode) strip external CDN/Google Fonts assets.
 */
export function sanitizeIframeHtml(html: string, kitMode = false): string {
  const input = html || "";
  const chunks: string[] = [];
  const n = input.length;
  let pos = 0;
  let foreignDepth = 0;
  const tagHeadRe = /^<\/?([A-Za-z][A-Za-z0-9:-]*)/;

  while (pos < n) {
    const lt = input.indexOf("<", pos);
    if (lt === -1) {
      chunks.push(input.slice(pos));
      break;
    }
    if (lt > pos) chunks.push(input.slice(pos, lt));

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
    const { gt, selfClosing } = scanIframeHtmlTagEnd(input, lt);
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

    if (tag === "base") {
      continue;
    }
    if (tag === "meta") {
      const attrs = parseTagAttrsMap(attrRegion);
      const httpEquiv = decodeNumericEntities(attrs["http-equiv"] ?? "").trim().toLowerCase();
      if (httpEquiv === "refresh" || httpEquiv === "content-security-policy") {
        continue;
      }
    }

    chunks.push(input.slice(lt, afterName) + sanitizeTagAttrRegion(attrRegion) + ">");

    if ((tag === "svg" || tag === "math") && !selfClosing) {
      foreignDepth += 1;
      continue;
    }
    if (foreignDepth === 0 && HTML_RAW_TEXT_TAGS.has(tag)) {
      const closeInfo = findRawTextCloseTag(input, tag, pos);
      if (closeInfo) {
        chunks.push(input.slice(pos, closeInfo.closeEnd));
        pos = closeInfo.closeEnd;
      } else {
        chunks.push(input.slice(pos));
        pos = n;
      }
    }
  }

  let cleaned = chunks.join("");
  if (kitMode) {
    cleaned = stripExternalKitAssets(cleaned);
  }
  return cleaned;
}

export interface IframeThemeSnapshot {
  mode: "light" | "dark";
  theme: string;
  bg: string;
  fg: string;
  accent: string;
  border: string;
  surface?: string;
  secondary?: string;
  fg2?: string;
  muted?: string;
  accentDim?: string;
  onAccent?: string;
  borderStrong?: string;
  ok?: string;
  warn?: string;
  risk?: string;
  info?: string;
}

const LIGHT_IFRAME_THEME: IframeThemeSnapshot = {
  mode: "light",
  theme: "light",
  bg: "#f7f5f0",
  fg: "#1e1b18",
  accent: "#a84b18",
  border: "#e3ddd1",
  surface: "#ffffff",
  secondary: "#f1ede4",
  fg2: "#4c463f",
  muted: "#6e665d",
  accentDim: "#f3e7dc",
  onAccent: "#ffffff",
  borderStrong: "#8a8175",
  ok: "#1e6f43",
  warn: "#9a5700",
  risk: "#b83227",
  info: "#1e4e79",
};

const DARK_IFRAME_THEME: IframeThemeSnapshot = {
  mode: "dark",
  theme: "dark",
  bg: "#181614",
  fg: "#ede9e2",
  accent: "#e0834f",
  border: "#342f2a",
  surface: "#211e1b",
  secondary: "#2b2723",
  fg2: "#c8c1b7",
  muted: "#a39b90",
  accentDim: "#342419",
  onAccent: "#181614",
  borderStrong: "#857c71",
  ok: "#5ed08c",
  warn: "#f0b74a",
  risk: "#f0736e",
  info: "#7ba7e0",
};

const DEFAULT_IFRAME_THEME: IframeThemeSnapshot = LIGHT_IFRAME_THEME;

function sanitizeCssValue(value: string, fallback: string): string {
  const cleaned = value.replace(/[;<>{}]/g, "").trim();
  return cleaned || fallback;
}

/**
 * Snapshot the host document's resolved palette so sandboxed widgets can
 * initialize and track host themes without re-writing `srcdoc`.
 *
 * When `forcedMode` is supplied and differs from the current DOM class/dataset
 * (e.g., while `document.startViewTransition()` has queued the `.dark` toggle),
 * returns the authoritative Warm Paper / Night Study palette directly.
 */
export function readHostIframeTheme(
  forcedMode?: "light" | "dark",
): IframeThemeSnapshot {
  if (typeof document === "undefined" || typeof window === "undefined") {
    return forcedMode === "dark" ? DARK_IFRAME_THEME : LIGHT_IFRAME_THEME;
  }
  const root = document.documentElement;
  const domDark =
    root.dataset.themeMode === "dark" || root.classList.contains("dark");
  const domMode: "light" | "dark" = domDark ? "dark" : "light";
  if (forcedMode && forcedMode !== domMode) {
    return forcedMode === "dark" ? DARK_IFRAME_THEME : LIGHT_IFRAME_THEME;
  }
  const defaults = domMode === "dark" ? DARK_IFRAME_THEME : LIGHT_IFRAME_THEME;
  const styles = window.getComputedStyle(root);
  const readVar = (name: string, fallback: string) =>
    sanitizeCssValue(styles.getPropertyValue(name), fallback);
  return {
    mode: domMode,
    theme: sanitizeCssValue(root.dataset.theme || domMode, domMode),
    bg: readVar("--background", defaults.bg),
    fg: readVar("--foreground", defaults.fg),
    accent: readVar("--primary", defaults.accent),
    border: readVar("--border", defaults.border),
    surface: readVar("--card", defaults.surface!),
    secondary: readVar("--secondary", defaults.secondary!),
    fg2: readVar("--foreground-secondary", defaults.fg2!),
    muted: readVar("--muted-foreground", defaults.muted!),
    accentDim: readVar("--accent", defaults.accentDim!),
    onAccent: readVar("--primary-foreground", defaults.onAccent!),
    borderStrong: defaults.borderStrong!,
    ok: readVar("--success", defaults.ok!),
    warn: readVar("--warning", defaults.warn!),
    risk: readVar("--danger-text", defaults.risk!),
    info: readVar("--info", defaults.info!),
  };
}

function buildIframeThemeHead(
  theme: IframeThemeSnapshot,
  kitMode = false,
  hasViewport = true,
): string {
  const mode = theme.mode === "dark" ? "dark" : "light";
  const defaults = mode === "dark" ? DARK_IFRAME_THEME : LIGHT_IFRAME_THEME;
  const safeTheme = sanitizeCssValue(theme.theme, defaults.theme);
  const bg = sanitizeCssValue(theme.bg, defaults.bg);
  const fg = sanitizeCssValue(theme.fg, defaults.fg);
  const accent = sanitizeCssValue(theme.accent, defaults.accent);
  const border = sanitizeCssValue(theme.border, defaults.border);
  const surface = sanitizeCssValue(theme.surface ?? "", defaults.surface!);
  const secondary = sanitizeCssValue(theme.secondary ?? "", defaults.secondary!);
  const fg2 = sanitizeCssValue(theme.fg2 ?? "", defaults.fg2!);
  const muted = sanitizeCssValue(theme.muted ?? "", defaults.muted!);
  const accentDim = sanitizeCssValue(theme.accentDim ?? "", defaults.accentDim!);
  const onAccent = sanitizeCssValue(theme.onAccent ?? "", defaults.onAccent!);
  const borderStrong = sanitizeCssValue(theme.borderStrong ?? "", defaults.borderStrong!);
  const ok = sanitizeCssValue(theme.ok ?? "", defaults.ok!);
  const warn = sanitizeCssValue(theme.warn ?? "", defaults.warn!);
  const risk = sanitizeCssValue(theme.risk ?? "", defaults.risk!);
  const info = sanitizeCssValue(theme.info ?? "", defaults.info!);

  const parts: string[] = [];
  if (kitMode && !hasViewport) {
    parts.push('<meta name="viewport" content="width=device-width, initial-scale=1.0">');
  }
  parts.push(
    `<meta name="color-scheme" content="${mode}" data-dt-color-scheme>`,
    `<style data-dt-theme-tokens data-dt-initial-theme="${safeTheme}">`,
    `:root{--dt-bg:${bg};--dt-fg:${fg};--dt-accent:${accent};--dt-border:${border};--dt-surface:${surface};--dt-secondary:${secondary};--dt-fg-2:${fg2};--dt-muted:${muted};--dt-accent-dim:${accentDim};--dt-on-accent:${onAccent};--dt-border-strong:${borderStrong};--dt-ok:${ok};--dt-warn:${warn};--dt-risk:${risk};--dt-info:${info};--dt-color-scheme:${mode};color-scheme:var(--dt-color-scheme,${mode});}`,
    `:where(html[data-dt-theme-follow="true"] body){background-color:var(--dt-bg);color:var(--dt-fg);}`,
    `</style>`,
  );
  return parts.join("\n  ");
}

function setHtmlThemeModeAttr(html: string, mode: "light" | "dark"): string {
  const masked = maskHtmlForTagSearch(html, true);
  const m = /<html\b([^>]*)>/i.exec(masked);
  if (!m) return html;
  const origTag = html.slice(m.index, m.index + m[0].length);
  const attrs = origTag.slice(5, -1);
  let updatedTag: string;
  if (/\bdata-dt-theme-mode\s*=/i.test(attrs)) {
    const updatedAttrs = attrs.replace(
      /\bdata-dt-theme-mode\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)/i,
      `data-dt-theme-mode="${mode}"`,
    );
    updatedTag = `<html${updatedAttrs}>`;
  } else {
    updatedTag = `<html${attrs} data-dt-theme-mode="${mode}">`;
  }
  return html.slice(0, m.index) + updatedTag + html.slice(m.index + m[0].length);
}

function insertBeforeLastTag(html: string, closeTag: string, chunk: string): string | null {
  const tagName = closeTag.replace(/^<\/|>$/g, "").trim();
  const masked = maskHtmlForTagSearch(html, true);
  const idx = findLastRegexIndex(masked, new RegExp(`</${tagName}\\s*>`, "gi"));
  if (idx === -1) return null;
  return html.slice(0, idx) + chunk + "\n" + html.slice(idx);
}

function prependPreservingDoctype(html: string, chunk: string): string {
  const doctypeM = /^\s*<!doctype\b[^>]*>/i.exec(html);
  if (doctypeM) {
    const insertAt = doctypeM.index + doctypeM[0].length;
    return html.slice(0, insertAt) + "\n" + chunk + "\n" + html.slice(insertAt).replace(/^\r?\n/, "");
  }
  return chunk + "\n" + html;
}

function injectThemeHead(
  html: string,
  theme: IframeThemeSnapshot,
  kitMode = false,
): string {
  const mode = theme.mode === "dark" ? "dark" : "light";
  const hasViewport = kitMode ? hasMetaTagByName(html, "viewport") : true;
  const themeHead = buildIframeThemeHead(theme, kitMode, hasViewport);
  let cleaned = stripHtmlElements(
    html,
    (tag, attrs) =>
      tag === "meta" &&
      decodeNumericEntities(attrs.name ?? "").trim().toLowerCase() === "color-scheme",
  );
  cleaned = setHtmlThemeModeAttr(cleaned, mode);

  const masked = maskHtmlForTagSearch(cleaned, true);
  const headCloseIdx = findLastRegexIndex(masked, /<\/head\s*>/gi);
  if (headCloseIdx !== -1) {
    return cleaned.slice(0, headCloseIdx) + themeHead + "\n" + cleaned.slice(headCloseIdx);
  }
  const headOpenM = /<head\b[^>]*>/i.exec(masked);
  if (headOpenM) {
    const insertAt = headOpenM.index + headOpenM[0].length;
    return cleaned.slice(0, insertAt) + "\n  " + themeHead + cleaned.slice(insertAt);
  }
  return prependPreservingDoctype(cleaned, themeHead);
}

function injectKitAssets(html: string): string {
  let out = html;
  const kitStyle = `<style data-lucern-kit>\n${LUCERN_VIZ_KIT_CSS}\n</style>`;

  const maskedForHead = maskHtmlForTagSearch(out, true);
  const headCloseIdx = findLastRegexIndex(maskedForHead, /<\/head\s*>/gi);
  const firstStyleM = /<style\b/i.exec(maskedForHead);
  const firstStyleIdx = firstStyleM ? firstStyleM.index : -1;
  if (firstStyleIdx !== -1 && (headCloseIdx === -1 || firstStyleIdx < headCloseIdx)) {
    out = out.slice(0, firstStyleIdx) + kitStyle + "\n" + out.slice(firstStyleIdx);
  } else if (headCloseIdx !== -1) {
    out = out.slice(0, headCloseIdx) + kitStyle + "\n" + out.slice(headCloseIdx);
  } else {
    out = kitStyle + "\n" + out;
  }

  const defsSvg = dedupeKitDefsSvg(out);
  if (defsSvg) {
    const maskedForBody = maskHtmlForTagSearch(out, true);
    const bodyOpenM = /<body\b[^>]*>/i.exec(maskedForBody);
    if (bodyOpenM) {
      const insertAt = bodyOpenM.index + bodyOpenM[0].length;
      out = out.slice(0, insertAt) + "\n" + defsSvg + out.slice(insertAt);
    } else {
      out = defsSvg + "\n" + out;
    }
  }

  const kitScript = `<script data-lucern-kit>\n${LUCERN_VIZ_KIT_JS}\n</` + "script>";
  const withScript =
    insertBeforeLastTag(out, "</body>", kitScript) ??
    insertBeforeLastTag(out, "</html>", kitScript) ??
    out + "\n" + kitScript;
  return withScript;
}

export interface PrepareIframeOptions {
  nonce?: string;
}

export function createIframeBridgeNonce(): string {
  try {
    if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
      return crypto.randomUUID().replace(/-/g, "").slice(0, 24);
    }
  } catch {
    /* fallback below */
  }
  return (
    Date.now().toString(36) +
    Math.random().toString(36).slice(2, 12)
  ).slice(0, 24);
}

function serializeNonceLiteral(nonce?: string): string {
  const clean = String(nonce || "")
    .replace(/[^A-Za-z0-9_-]/g, "")
    .slice(0, 48);
  return JSON.stringify(clean);
}

/**
 * Early runtime-health hook injected at the top of `<head>` BEFORE author scripts
 * execute so synchronous `window.onerror` throws and `unhandledrejection` errors
 * are captured and reported with nonce verification.
 */
function buildEarlyHealthScript(nonce?: string): string {
  const nonceLit = serializeNonceLiteral(nonce);
  return (
    `<script data-dt-health-early>
(function () {
  var BRIDGE_NONCE = ${nonceLit};
  window.__dtBridgeNonce = BRIDGE_NONCE;
  window.__dtHealthSent = false;
  function compactStack(err) {
    try {
      var raw = err && typeof err.stack === "string" ? err.stack : "";
      if (!raw) return "";
      return raw.split(/[\\r\\n]+/).slice(0, 4).join(" | ").replace(/\\s+/g, " ").trim().slice(0, 360);
    } catch (e) {
      return "";
    }
  }
  window.__dtReportHealth = function (status, phase, message, meta) {
    try {
      if (status === "error") {
        if (window.__dtHealthSent) return;
        window.__dtHealthSent = true;
      }
      var payload = {
        type: "dt:visualize-health",
        nonce: BRIDGE_NONCE,
        status: status === "ok" ? "ok" : "error",
        phase: String(phase || "runtime_error").slice(0, 40),
        message: String(message || "").replace(/[\\r\\n\\t]+/g, " ").trim().slice(0, 320)
      };
      if (meta && typeof meta === "object") {
        if (typeof meta.line === "number" && isFinite(meta.line) && meta.line > 0) {
          payload.line = Math.floor(meta.line);
        }
        if (typeof meta.col === "number" && isFinite(meta.col) && meta.col > 0) {
          payload.col = Math.floor(meta.col);
        }
        if (typeof meta.stack === "string" && meta.stack.trim()) {
          payload.stack = meta.stack.replace(/[\\r\\n\\t]+/g, " ").trim().slice(0, 360);
        }
      }
      parent.postMessage(payload, "*");
    } catch (e) {}
  };
  window.addEventListener("error", function (ev) {
    try {
      var msg = (ev && (ev.message || (ev.error && ev.error.message))) || "Runtime script error";
      window.__dtReportHealth("error", "runtime_error", msg, {
        line: ev && typeof ev.lineno === "number" ? ev.lineno : 0,
        col: ev && typeof ev.colno === "number" ? ev.colno : 0,
        stack: compactStack(ev && ev.error)
      });
      if (ev && typeof ev.preventDefault === "function") ev.preventDefault();
    } catch (e) {}
  });
  var prevOnError = window.onerror;
  window.onerror = function (msg, src, line, col, err) {
    try {
      var detail = (err && err.message) ? err.message : String(msg || "Runtime script error");
      window.__dtReportHealth("error", "runtime_error", detail, {
        line: typeof line === "number" ? line : 0,
        col: typeof col === "number" ? col : 0,
        stack: compactStack(err)
      });
    } catch (e) {}
    if (typeof prevOnError === "function") {
      try { prevOnError.apply(this, arguments); } catch (e) {}
    }
    return true;
  };
  window.addEventListener("unhandledrejection", function (ev) {
    try {
      var reason = ev && ev.reason;
      var msg = (reason && reason.message) ? reason.message : String(reason || "Unhandled promise rejection");
      window.__dtReportHealth("error", "unhandled_rejection", msg, {
        stack: compactStack(reason)
      });
      if (ev && typeof ev.preventDefault === "function") ev.preventDefault();
    } catch (e) {}
  });
})();
<` + "/script>"
  );
}

/**
 * Bridge injected into every widget iframe. The iframe runs in a null origin
 * (sandbox="allow-scripts", no allow-same-origin), so it talks to the host only
 * via postMessage:
 *   - `window.sendPrompt(text, state?)` → posts a follow-up question; the host
 *     prefills it into the composer (the widget analogue of an SVG data-prompt).
 *   - throttled passive observation of `<input>`/`<select>`/`window.__lucernState`
 *     posts `dt:visualize-state` with nonce so direct chat follow-ups see live
 *     slider values without clicking an in-widget button.
 *   - post-mount blank-canvas / zero-height check posts `dt:visualize-health`
 *     with nonce so the host can trigger at most 1 silent repair or degrade honestly.
 *   - observers post the current body content height so the host can grow and
 *     shrink the iframe instead of retaining an old viewport height.
 *   - `dt:theme-change` from the host updates `--dt-*` tokens, `data-dt-theme-mode`,
 *     `<meta name="color-scheme">` and dispatches `dt:theme-change` in place.
 */
function buildBridgeScript(nonce?: string): string {
  const nonceLit = serializeNonceLiteral(nonce);
  return (
    `<script data-dt-bridge>
(function () {
  var BRIDGE_NONCE = window.__dtBridgeNonce || ${nonceLit};

  function sanitizeStateMap(state) {
    if (!state || typeof state !== "object" || Array.isArray(state)) return null;
    var cleanState = {};
    var keys = Object.keys(state);
    var count = 0;
    for (var i = 0; i < keys.length && count < 16; i++) {
      var k = String(keys[i] || "").replace(/[\\r\\n\\t]+/g, " ").trim().slice(0, 40);
      if (!k || k === "__proto__" || k === "constructor" || k === "prototype") continue;
      var v = state[keys[i]];
      if (typeof v === "number" && isFinite(v)) {
        cleanState[k] = Number(v.toFixed(4));
        count++;
      } else if (typeof v === "boolean") {
        cleanState[k] = v;
        count++;
      } else if (typeof v === "string") {
        var cleanStr = v.replace(/[\\r\\n\\t]+/g, " ").trim().slice(0, 80);
        if (cleanStr) {
          cleanState[k] = cleanStr;
          count++;
        }
      } else if (Array.isArray(v)) {
        var arr = [];
        for (var j = 0; j < v.length && arr.length < 6; j++) {
          var item = v[j];
          if (typeof item === "number" && isFinite(item)) {
            arr.push(Number(item.toFixed(4)));
          } else if (typeof item === "boolean") {
            arr.push(item);
          } else if (typeof item === "string") {
            var cleanItem = item.replace(/[\\r\\n\\t]+/g, " ").trim().slice(0, 24);
            if (cleanItem) arr.push(cleanItem);
          }
        }
        if (arr.length > 0) {
          cleanState[k] = arr;
          count++;
        }
      }
    }
    return count > 0 ? cleanState : null;
  }

  window.sendPrompt = function (text, state) {
    try {
      var payload = {
        type: "dt:visualize-prompt",
        text: String(text || "")
      };
      if (BRIDGE_NONCE) payload.nonce = BRIDGE_NONCE;
      var cleanState = sanitizeStateMap(state);
      if (cleanState) payload.state = cleanState;
      parent.postMessage(payload, "*");
    } catch (error) {}
  };

  function extractLabelText(labelEl) {
    if (!labelEl) return "";
    try {
      var clone = labelEl.cloneNode(true);
      var strip = clone.querySelectorAll("select, option, input, textarea, output, button, script, style");
      for (var i = 0; i < strip.length; i++) {
        if (strip[i].parentNode) strip[i].parentNode.removeChild(strip[i]);
      }
      return (clone.textContent || "").replace(/\\s+/g, " ").replace(/[\\s:：]+$/g, "").trim();
    } catch (e) {
      return "";
    }
  }

  function resolveControlKey(el, fallbackIdx) {
    try {
      var explicit = el.getAttribute("data-state-key") || el.getAttribute("aria-label");
      if (explicit && explicit.trim()) return explicit.trim().slice(0, 40);
      if (el.id) {
        var lbl = document.querySelector('label[for="' + el.id.replace(/"/g, "") + '"]');
        var lblTxt = extractLabelText(lbl);
        if (lblTxt) {
          return lblTxt.slice(0, 40);
        }
      }
      var parentLbl = el.closest ? el.closest("label") : null;
      var parentTxt = extractLabelText(parentLbl);
      if (parentTxt) {
        return parentTxt.slice(0, 40);
      }
      if (el.name && String(el.name).trim()) return String(el.name).trim().slice(0, 40);
      if (el.id && String(el.id).trim()) return String(el.id).trim().slice(0, 40);
    } catch (e) {}
    return (el.type || el.tagName || "ctrl").toLowerCase() + "_" + fallbackIdx;
  }

  function collectPassiveState() {
    var raw = {};
    var hasAny = false;
    try {
      var custom = null;
      if (typeof window.getLucernState === "function") {
        custom = window.getLucernState();
      } else if (window.__lucernState && typeof window.__lucernState === "object") {
        custom = window.__lucernState;
      }
      if (custom && typeof custom === "object" && !Array.isArray(custom)) {
        var cKeys = Object.keys(custom);
        for (var c = 0; c < cKeys.length && c < 16; c++) {
          raw[cKeys[c]] = custom[cKeys[c]];
          hasAny = true;
        }
      }
      var controls = document.querySelectorAll("input, select, textarea");
      for (var i = 0; i < controls.length; i++) {
        var el = controls[i];
        var tag = (el.tagName || "").toLowerCase();
        var type = (el.type || "").toLowerCase();
        if (type === "password" || type === "hidden" || type === "file" || type === "button" || type === "submit" || type === "reset") {
          continue;
        }
        var key = resolveControlKey(el, i);
        if (!key || Object.prototype.hasOwnProperty.call(raw, key)) continue;
        if (type === "checkbox") {
          raw[key] = Boolean(el.checked);
          hasAny = true;
        } else if (type === "radio") {
          if (el.checked) {
            raw[key] = el.value;
            hasAny = true;
          }
        } else if (type === "range" || type === "number") {
          var num = Number(el.value);
          if (isFinite(num)) {
            raw[key] = num;
            hasAny = true;
          }
        } else if (tag === "select") {
          var selOpt = el.options && el.selectedIndex >= 0 ? el.options[el.selectedIndex] : null;
          var selVal = (selOpt && selOpt.text ? selOpt.text : el.value || "").trim();
          if (selVal) {
            raw[key] = selVal;
            hasAny = true;
          }
        } else if (typeof el.value === "string" && el.value.trim()) {
          raw[key] = el.value.trim();
          hasAny = true;
        }
      }
    } catch (e) {}
    return hasAny ? sanitizeStateMap(raw) : null;
  }

  var lastPostedStateJson = "";
  var baselineStateJson = "";
  var stateTimer = 0;

  function emitObservedState(explicitState, forceEmit) {
    try {
      var snap = explicitState ? sanitizeStateMap(explicitState) : collectPassiveState();
      if (!snap) return;
      var serialized = JSON.stringify(snap);
      if (!forceEmit) {
        if (serialized === lastPostedStateJson) return;
        if (!lastPostedStateJson && serialized === baselineStateJson) return;
      }
      lastPostedStateJson = serialized;
      parent.postMessage({
        type: "dt:visualize-state",
        nonce: BRIDGE_NONCE,
        state: snap
      }, "*");
    } catch (e) {}
  }

  window.reportVisualState = function (state) {
    emitObservedState(state, true);
  };

  function scheduleObservedState(forceEmit) {
    if (stateTimer) clearTimeout(stateTimer);
    stateTimer = setTimeout(function () {
      stateTimer = 0;
      emitObservedState(null, Boolean(forceEmit));
    }, 150);
  }

  function startPassiveStateObservers() {
    try {
      var initial = collectPassiveState();
      baselineStateJson = initial ? JSON.stringify(initial) : "";
    } catch (e) {}
    document.addEventListener("input", function () { scheduleObservedState(true); }, true);
    document.addEventListener("change", function () { scheduleObservedState(true); }, true);
    document.addEventListener("pointerup", function () { scheduleObservedState(false); }, true);
    document.addEventListener("click", function (ev) {
      var target = ev && ev.target;
      if (target && target.closest && target.closest("button, [role='switch'], [aria-pressed]")) {
        scheduleObservedState(false);
      }
    }, true);
  }

  function isTransparent(value) {
    return !value || value === "transparent" || value === "rgba(0, 0, 0, 0)";
  }

  function detectAuthorBackground() {
    try {
      var root = document.documentElement;
      var body = document.body;
      if (!root || !body) return;
      if (root.hasAttribute("data-register") || root.hasAttribute("data-lucern-kit")) return;
      var htmlBg = window.getComputedStyle(root).backgroundColor;
      var bodyBg = window.getComputedStyle(body).backgroundColor;
      var inlineBg = body.getAttribute("bgcolor") || body.style.background || body.style.backgroundColor || root.style.background || root.style.backgroundColor;
      if (!inlineBg && isTransparent(htmlBg) && isTransparent(bodyBg)) {
        root.setAttribute("data-dt-theme-follow", "true");
      } else {
        root.setAttribute("data-dt-author-bg", "true");
      }
    } catch (error) {}
  }

  var THEME_VAR_MAP = [
    ["bg", "--dt-bg"],
    ["fg", "--dt-fg"],
    ["accent", "--dt-accent"],
    ["border", "--dt-border"],
    ["surface", "--dt-surface"],
    ["secondary", "--dt-secondary"],
    ["fg2", "--dt-fg-2"],
    ["muted", "--dt-muted"],
    ["accentDim", "--dt-accent-dim"],
    ["onAccent", "--dt-on-accent"],
    ["borderStrong", "--dt-border-strong"],
    ["ok", "--dt-ok"],
    ["warn", "--dt-warn"],
    ["risk", "--dt-risk"],
    ["info", "--dt-info"]
  ];

  function applyHostTheme(payload) {
    if (!payload || typeof payload !== "object") return;
    try {
      var root = document.documentElement;
      for (var i = 0; i < THEME_VAR_MAP.length; i++) {
        var pair = THEME_VAR_MAP[i];
        var val = payload[pair[0]];
        if (typeof val === "string" && val) root.style.setProperty(pair[1], val);
      }
      var mode = payload.mode === "dark" ? "dark" : "light";
      root.style.setProperty("--dt-color-scheme", mode);
      root.setAttribute("data-dt-theme-mode", mode);
      if (typeof payload.theme === "string" && payload.theme) {
        root.setAttribute("data-theme", payload.theme);
      }
      var meta = document.querySelector('meta[data-dt-color-scheme], meta[name="color-scheme"]');
      if (meta) meta.setAttribute("content", mode);
      window.dispatchEvent(new CustomEvent("dt:theme-change", { detail: payload }));
    } catch (error) {}
  }

  window.addEventListener("message", function (event) {
    var data = event && event.data;
    if (data && data.type === "dt:theme-change") {
      applyHostTheme(data);
    }
  });

  function reportHeight() {
    try {
      var body = document.body;
      var root = document.documentElement;
      var bodyScroll = body && body.scrollHeight > 0 ? body.scrollHeight : 0;
      var rootScroll = root && root.scrollHeight > 0 ? root.scrollHeight : 0;
      var cardBottom = 0;
      if (body && body.querySelector) {
        var card = body.querySelector(".kit-card");
        if (card && card.getBoundingClientRect) {
          var cr = card.getBoundingClientRect();
          if (cr && isFinite(cr.bottom) && cr.bottom > 0) {
            cardBottom = Math.ceil(cr.bottom) + 12;
          }
        }
      }
      var height = Math.max(bodyScroll, rootScroll, cardBottom);
      if (!height || !isFinite(height)) height = rootScroll || 0;
      var heightPayload = {
        type: "dt:visualize-height",
        height: height
      };
      if (BRIDGE_NONCE) heightPayload.nonce = BRIDGE_NONCE;
      parent.postMessage(heightPayload, "*");
    } catch (error) {}
  }

  function extractVisibleBodyText(bodyEl) {
    if (!bodyEl) return "";
    if (typeof bodyEl.innerText === "string") {
      return bodyEl.innerText.replace(/\\s+/g, " ").trim();
    }
    try {
      var clone = bodyEl.cloneNode(true);
      var ignored = clone.querySelectorAll("script, style, noscript, template");
      for (var k = 0; k < ignored.length; k++) {
        if (ignored[k].parentNode) ignored[k].parentNode.removeChild(ignored[k]);
      }
      return (clone.textContent || "").replace(/\\s+/g, " ").trim();
    } catch (e) {
      return "";
    }
  }

  function measureRenderedContentHeight(bodyEl) {
    if (!bodyEl) return 0;
    var maxH = 0;
    try {
      if (bodyEl.getBoundingClientRect) {
        var br = bodyEl.getBoundingClientRect();
        if (br && isFinite(br.height)) maxH = Math.max(maxH, br.height);
      }
      var kids = bodyEl.children || [];
      for (var i = 0; i < kids.length; i++) {
        var el = kids[i];
        var tag = (el.tagName || "").toLowerCase();
        if (tag === "script" || tag === "style" || tag === "noscript" || tag === "template" || tag === "link" || tag === "meta") {
          continue;
        }
        if (el.getBoundingClientRect) {
          var r = el.getBoundingClientRect();
          if (r && isFinite(r.height)) maxH = Math.max(maxH, r.height);
        }
      }
      if (maxH <= 0 && bodyEl.scrollHeight > 0) {
        maxH = bodyEl.scrollHeight;
      }
    } catch (e) {}
    return maxH;
  }

  function isCanvasNonBlank(cv) {
    if (!cv || !(cv.width > 0 && cv.height > 0)) return false;
    try {
      if (cv.getBoundingClientRect) {
        var rect = cv.getBoundingClientRect();
        if (rect && (rect.width === 0 || rect.height === 0)) {
          // Only treat zero-size layout box as hidden if layout engine is active (body has nonzero width)
          var bodyRect = document.body && document.body.getBoundingClientRect ? document.body.getBoundingClientRect() : null;
          if (bodyRect && bodyRect.width > 0) return false;
        }
      }
      var ctx = cv.getContext ? cv.getContext("2d") : null;
      if (!ctx || typeof ctx.getImageData !== "function") {
        // WebGL / non-2D canvas or headless stub without 2D pixel buffer: assume live
        return true;
      }
      var w = Math.min(cv.width, 1200);
      var h = Math.min(cv.height, 900);
      var img = ctx.getImageData(0, 0, w, h);
      var data = img && img.data;
      if (!data || data.length < 4) return false;
      var r0 = data[0], g0 = data[1], b0 = data[2], a0 = data[3];
      var anyOpaque = a0 > 0;
      var hasVariance = false;
      for (var p = 4; p < data.length; p += 4) {
        var a = data[p + 3];
        if (a > 0) anyOpaque = true;
        if (data[p] !== r0 || data[p + 1] !== g0 || data[p + 2] !== b0 || a !== a0) {
          hasVariance = true;
          if (anyOpaque) return true;
        }
      }
      return anyOpaque && hasVariance;
    } catch (e) {
      return true;
    }
  }

  var healthOkSent = false;
  var blankRetryTimer = 0;

  function isElementVisiblyRendered(el, hasLayoutEngine) {
    if (!el) return false;
    try {
      if (el.hidden) return false;
      var style = typeof window.getComputedStyle === "function" ? window.getComputedStyle(el) : null;
      if (style && (style.display === "none" || style.visibility === "hidden" || style.opacity === "0")) {
        return false;
      }
      if (hasLayoutEngine && el.getBoundingClientRect) {
        var r = el.getBoundingClientRect();
        if (r && (r.width <= 0 || r.height <= 0)) return false;
      }
    } catch (e) {}
    return true;
  }

  function assessMountHealth() {
    var body = document.body;
    if (!body) {
      return { ok: false, reason: "Missing document body" };
    }
    var bodyRect = body.getBoundingClientRect ? body.getBoundingClientRect() : null;
    var hasLayoutEngine = Boolean(bodyRect && bodyRect.width > 0);
    var contentHeight = measureRenderedContentHeight(body);
    if (hasLayoutEngine && contentHeight <= 8) {
      return { ok: false, reason: "Widget collapsed to zero height" };
    }
    var visibleText = extractVisibleBodyText(body);
    var svgs = body.querySelectorAll("svg");
    var hasDrawableSvg = false;
    for (var s = 0; s < svgs.length; s++) {
      var svgEl = svgs[s];
      if (
        (svgEl.dataset && "lucernDefs" in svgEl.dataset) ||
        svgEl.getAttribute("aria-hidden") === "true" ||
        !isElementVisiblyRendered(svgEl, hasLayoutEngine)
      ) {
        continue;
      }
      var primitives = svgEl.querySelectorAll("path, circle, rect, line, polygon, polyline, ellipse, text, use, image");
      for (var pr = 0; pr < primitives.length; pr++) {
        var node = primitives[pr];
        if (node.closest && node.closest("defs, symbol, clipPath, mask, pattern, marker")) {
          continue;
        }
        hasDrawableSvg = true;
        break;
      }
      if (hasDrawableSvg) break;
    }
    var canvases = body.querySelectorAll("canvas");
    var hasLiveCanvas = false;
    for (var c = 0; c < canvases.length; c++) {
      if (isCanvasNonBlank(canvases[c])) {
        hasLiveCanvas = true;
        break;
      }
    }
    var controlEls = body.querySelectorAll("input, select, button, table, img");
    var hasControls = false;
    for (var ci = 0; ci < controlEls.length; ci++) {
      var ctrl = controlEls[ci];
      if ((ctrl.type || "").toLowerCase() === "hidden") continue;
      if (isElementVisiblyRendered(ctrl, hasLayoutEngine)) {
        hasControls = true;
        break;
      }
    }
    if (contentHeight <= 8 && !hasDrawableSvg && !hasLiveCanvas && !hasControls && visibleText.length < 2) {
      return { ok: false, reason: "Widget collapsed to zero height" };
    }
    if (!hasDrawableSvg && !hasLiveCanvas && !hasControls && visibleText.length < 2) {
      return {
        ok: false,
        reason: canvases.length > 0 ? "Widget canvas remained blank after mount" : "Widget mounted with empty canvas/DOM"
      };
    }
    return { ok: true, reason: "" };
  }

  function runPostMountHealthCheck(isFinalAttempt) {
    try {
      if (window.__dtHealthSent || healthOkSent) return;
      var verdict = assessMountHealth();
      if (verdict.ok) {
        healthOkSent = true;
        if (blankRetryTimer) {
          clearTimeout(blankRetryTimer);
          blankRetryTimer = 0;
        }
        if (window.__dtReportHealth) window.__dtReportHealth("ok", "mounted", "");
        return;
      }
      if (!isFinalAttempt) {
        if (!blankRetryTimer) {
          blankRetryTimer = setTimeout(function () {
            blankRetryTimer = 0;
            runPostMountHealthCheck(true);
          }, 950);
        }
        return;
      }
      if (window.__dtReportHealth) {
        window.__dtReportHealth("error", "blank_render", verdict.reason || "Widget mounted with empty canvas/DOM");
      }
    } catch (e) {}
  }

  var scheduledFrame = 0;
  function scheduleHeightReport() {
    if (scheduledFrame) return;
    var run = function () {
      scheduledFrame = 0;
      reportHeight();
    };
    scheduledFrame = typeof requestAnimationFrame === "function"
      ? requestAnimationFrame(run)
      : setTimeout(run, 0);
  }

  function startHeightObservers() {
    detectAuthorBackground();
    startPassiveStateObservers();
    try {
      var body = document.body;
      if (body && typeof ResizeObserver !== "undefined") {
        var resizeObserver = new ResizeObserver(scheduleHeightReport);
        resizeObserver.observe(body);
      }
      if (body && typeof MutationObserver !== "undefined") {
        var mutationObserver = new MutationObserver(scheduleHeightReport);
        mutationObserver.observe(body, {
          attributes: true,
          characterData: true,
          childList: true,
          subtree: true
        });
      }
      scheduleHeightReport();
    } catch (error) {
      reportHeight();
    }
    setTimeout(function () { runPostMountHealthCheck(false); }, 350);
  }

  if (document.body) {
    startHeightObservers();
  } else {
    document.addEventListener("DOMContentLoaded", startHeightObservers, { once: true });
  }
  window.addEventListener("load", function () {
    scheduleHeightReport();
    setTimeout(function () { runPostMountHealthCheck(false); }, 350);
  });
})();
<` + "/script>"
  );
}

function injectEarlyHealth(html: string, nonce?: string): string {
  const script = buildEarlyHealthScript(nonce);
  const masked = maskHtmlForTagSearch(html, true);
  const headOpenM = /<head\b[^>]*>/i.exec(masked);
  if (headOpenM) {
    const insertAt = headOpenM.index + headOpenM[0].length;
    return html.slice(0, insertAt) + "\n" + script + html.slice(insertAt);
  }
  const htmlOpenM = /<html\b[^>]*>/i.exec(masked);
  if (htmlOpenM) {
    const insertAt = htmlOpenM.index + htmlOpenM[0].length;
    return html.slice(0, insertAt) + "\n" + script + html.slice(insertAt);
  }
  return prependPreservingDoctype(html, script);
}

function injectSandboxCsp(html: string, kitMode: boolean): string {
  const cspTag = kitMode ? LUCERN_KIT_OFFLINE_CSP : NON_KIT_SANDBOX_CSP;
  const masked = maskHtmlForTagSearch(html, true);
  const headOpenM = /<head\b[^>]*>/i.exec(masked);
  if (headOpenM) {
    const beforeHead = masked.slice(0, headOpenM.index);
    const hasExecutableBeforeHead = /<(?:script|link|style|img|iframe|object|embed|svg|audio|video|source)\b/i.test(
      beforeHead,
    );
    if (!hasExecutableBeforeHead) {
      const insertAt = headOpenM.index + headOpenM[0].length;
      return html.slice(0, insertAt) + "\n  " + cspTag + html.slice(insertAt);
    }
    return prependPreservingDoctype(html, cspTag);
  }
  const htmlOpenM = /<html\b[^>]*>/i.exec(masked);
  if (htmlOpenM) {
    const beforeHtml = masked.slice(0, htmlOpenM.index);
    const hasExecutableBeforeHtml = /<(?:script|link|style|img|iframe|object|embed|svg|audio|video|source)\b/i.test(
      beforeHtml,
    );
    if (!hasExecutableBeforeHtml) {
      const insertAt = htmlOpenM.index + htmlOpenM[0].length;
      return html.slice(0, insertAt) + "\n  " + cspTag + html.slice(insertAt);
    }
  }
  return prependPreservingDoctype(html, cspTag);
}

function injectBridge(html: string, nonce?: string): string {
  const bridge = buildBridgeScript(nonce);
  return (
    insertBeforeLastTag(html, "</body>", bridge) ??
    insertBeforeLastTag(html, "</html>", bridge) ??
    html + "\n" + bridge
  );
}

/**
 * Convenience: sanitize, escape raw KaTeX `<letter` hazards, inject KaTeX,
 * inject initial theme tokens/color-scheme, optionally inject opt-in Kit v2
 * CSS/defs/JS, then add early runtime health hooks, first-in-head offline CSP,
 * and the host bridge.
 */
export function prepareIframeHtml(
  html: string,
  initialTheme: IframeThemeSnapshot = DEFAULT_IFRAME_THEME,
  localHead = "",
  options?: PrepareIframeOptions,
): string {
  const kitMode = hasLucernKitOptIn(html);
  let out = sanitizeIframeHtml(html, kitMode);
  out = escapeKatexLtInHtml(out);
  out = injectKaTeX(out, localHead);
  out = injectThemeHead(out, initialTheme, kitMode);
  if (kitMode) {
    out = injectKitAssets(out);
  }
  out = injectEarlyHealth(out, options?.nonce);
  out = injectSandboxCsp(out, kitMode);
  return injectBridge(out, options?.nonce);
}
