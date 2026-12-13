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

/** Install the local runtime in the document head, including in old authored widgets. */
export function injectKaTeX(source: string, localHead: string): string {
  const html = source
    .replace(/<script\b[^>]*\bsrc\s*=\s*(["'])[^"']*\/(?:katex|auto-render)(?:\.min)?\.js(?:[?#][^"']*)?\1[^>]*>\s*<\/script\s*>/gi, "")
    .replace(/<link\b[^>]*\bhref\s*=\s*(["'])[^"']*\/katex(?:\.min)?\.css(?:[?#][^"']*)?\1[^>]*>/gi, "");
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
      if (httpEquiv === "refresh") {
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
  if (kitMode) {
    if (!hasViewport) {
      parts.push('<meta name="viewport" content="width=device-width, initial-scale=1.0">');
    }
    parts.push(LUCERN_KIT_OFFLINE_CSP);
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

function injectThemeHead(
  html: string,
  theme: IframeThemeSnapshot,
  kitMode = false,
): string {
  const mode = theme.mode === "dark" ? "dark" : "light";
  const maskedForAttrs = maskHtmlForTagSearch(html, false);
  const hasViewport = /<meta\b[^>]*\bname\s*=\s*["']?viewport["']?/i.test(maskedForAttrs);
  const themeHead = buildIframeThemeHead(theme, kitMode, hasViewport);
  let cleaned = html.replace(/<meta[^>]*name=["']?color-scheme["']?[^>]*>/gi, "");
  if (kitMode) {
    cleaned = cleaned.replace(
      /<meta\b[^>]*\bhttp-equiv\s*=\s*["']?Content-Security-Policy["']?[^>]*>/gi,
      "",
    );
  }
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
  return themeHead + "\n" + cleaned;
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

/**
 * Bridge injected into every widget iframe. The iframe runs in a null origin
 * (sandbox="allow-scripts", no allow-same-origin), so it talks to the host only
 * via postMessage:
 *   - `window.sendPrompt(text)` → posts a follow-up question; the host prefills
 *     it into the composer (the widget analogue of an SVG node's data-prompt).
 *   - observers post the current body content height so the host can grow and
 *     shrink the iframe instead of retaining an old viewport height.
 *   - `dt:theme-change` from the host updates `--dt-*` tokens, `data-dt-theme-mode`,
 *     `<meta name="color-scheme">` and dispatches `dt:theme-change` in place.
 */
const BRIDGE_SCRIPT =
  `<script data-dt-bridge>
(function () {
  window.sendPrompt = function (text, state) {
    try {
      var payload = {
        type: "dt:visualize-prompt",
        text: String(text || "")
      };
      if (state && typeof state === "object" && !Array.isArray(state)) {
        var cleanState = {};
        var keys = Object.keys(state);
        var count = 0;
        for (var i = 0; i < keys.length && count < 16; i++) {
          var k = String(keys[i] || "").trim().slice(0, 40);
          if (!k || k === "__proto__" || k === "constructor" || k === "prototype") continue;
          var v = state[keys[i]];
          if (typeof v === "number" && isFinite(v)) {
            cleanState[k] = v;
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
                arr.push(item);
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
        if (count > 0) payload.state = cleanState;
      }
      parent.postMessage(payload, "*");
    } catch (error) {}
  };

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
      var height = body && body.scrollHeight > 0
        ? body.scrollHeight
        : root.scrollHeight;
      if (!height || !isFinite(height)) height = root.scrollHeight || 0;
      parent.postMessage({
        type: "dt:visualize-height",
        height: height
      }, "*");
    } catch (error) {}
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
  }

  if (document.body) {
    startHeightObservers();
  } else {
    document.addEventListener("DOMContentLoaded", startHeightObservers, { once: true });
  }
  window.addEventListener("load", scheduleHeightReport);
})();
<` + "/script>";

function injectBridge(html: string): string {
  return (
    insertBeforeLastTag(html, "</body>", BRIDGE_SCRIPT) ??
    insertBeforeLastTag(html, "</html>", BRIDGE_SCRIPT) ??
    html + "\n" + BRIDGE_SCRIPT
  );
}

/**
 * Convenience: sanitize, escape raw KaTeX `<letter` hazards, inject KaTeX,
 * inject initial theme tokens/color-scheme, optionally inject opt-in Kit v2
 * CSS/defs/JS, then add the host bridge.
 */
export function prepareIframeHtml(
  html: string,
  initialTheme: IframeThemeSnapshot = DEFAULT_IFRAME_THEME,
  localHead = "",
): string {
  const kitMode = hasLucernKitOptIn(html);
  let out = sanitizeIframeHtml(html, kitMode);
  out = escapeKatexLtInHtml(out);
  out = injectKaTeX(out, localHead);
  out = injectThemeHead(out, initialTheme, kitMode);
  if (kitMode) {
    out = injectKitAssets(out);
  }
  return injectBridge(out);
}
