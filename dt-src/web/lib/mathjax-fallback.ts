"use client";

/**
 * Layer 4 — Lazy Offline MathJax SVG Rescue Engine.
 *
 * IMPORTANT: Never import this module statically from any normal page or
 * markdown bundle. It is loaded EXCLUSIVELY via dynamic `import()` inside
 * `MathErrorRescueCard` when a single formula actually triggers a KaTeX parse
 * error (`katex-error`). That guarantees zero initial bundle cost on 99% of
 * pages while providing full offline MathJax TeX coverage (e.g. `physics`
 * commutators/quantities, `amscd`, `mathtools`, `empheq`, `enclose`,
 * `newcommand`, `extpfeil`) for exotic academic papers.
 */

import { mathjax } from "mathjax-full/js/mathjax.js";
import { TeX } from "mathjax-full/js/input/tex.js";
import { SVG } from "mathjax-full/js/output/svg.js";
import { liteAdaptor } from "mathjax-full/js/adaptors/liteAdaptor.js";
import { RegisterHTMLHandler } from "mathjax-full/js/handlers/html.js";
import { AllPackages } from "mathjax-full/js/input/tex/AllPackages.js";
import { KATEX_ACADEMIC_MACROS } from "./katex-config";
import { sanitizeSvg } from "./svg-sanitize";

type MathJaxDocument = ReturnType<typeof mathjax.document>;

let cachedDoc: MathJaxDocument | null = null;
let cachedAdaptor: ReturnType<typeof liteAdaptor> | null = null;
const MAX_CACHE_ENTRIES = 200;
const svgCache = new Map<string, string | null>();

/**
 * Exclude error-swallowing packages (`noundefined`, `noerrors`) AND every
 * package that can emit active HTML/URI/action markup or mutate runtime
 * options (`html` -> `\href{javascript:...}` / `\style`, `action` ->
 * `\toggle`/`\mathtip`, `setoptions`, `configmacros`, `require`, `autoload`).
 * This preserves KaTeX's `trust: false` security boundary in Layer 4.
 */
const EXCLUDED_MATHJAX_PACKAGES = new Set([
  "noundefined",
  "noerrors",
  "html",
  "action",
  "setoptions",
  "require",
  "autoload",
]);

const MACRO_MUTATION_RE =
  /\\(?:g?def|[ex]def|let|newcommand|renewcommand|providecommand|DeclareMathOperator)\b/;
const UNSAFE_SVG_MARKUP_RE =
  /<(?:script|foreignobject|iframe|object|embed|a)\b|javascript\s*:|\bon[a-z]+\s*=/i;
const ROOT_VERTICAL_ALIGN_RE =
  /^<svg\b[^>]*\bstyle=(["'])[^"']*vertical-align\s*:\s*(-?\d+(?:\.\d+)?(?:ex|em|px))/i;

function createMathJaxInstance(): {
  doc: MathJaxDocument;
  adaptor: ReturnType<typeof liteAdaptor>;
} {
  const adaptor = liteAdaptor();
  RegisterHTMLHandler(adaptor);
  const packages = [
    ...AllPackages.filter((pkg) => !EXCLUDED_MATHJAX_PACKAGES.has(pkg)),
    "physics",
  ];
  const physicsNativeMacros = new Set([
    "dd",
    "dv",
    "pdv",
    "abs",
    "norm",
    "eval",
    "grad",
    "curl",
    "tr",
    "rank",
  ]);
  const texMacros: Record<string, string | [string, number]> = {};
  for (const [key, val] of Object.entries(KATEX_ACADEMIC_MACROS)) {
    const bare = key.replace(/^\\/, "");
    if (physicsNativeMacros.has(bare)) continue;
    const argIndices = (val.match(/#(\d)/g) ?? []).map((m) => Number(m.slice(1)));
    const argCount = argIndices.length > 0 ? Math.max(...argIndices) : 0;
    texMacros[bare] = argCount > 0 ? [val, argCount] : val;
  }

  const tex = new TeX({
    packages,
    macros: texMacros,
    formatError(_jax: unknown, err: Error) {
      throw err;
    },
  });
  const svg = new SVG({
    fontCache: "none",
  });
  return {
    doc: mathjax.document("", { InputJax: tex, OutputJax: svg }),
    adaptor,
  };
}

function getMathJaxInstance(isolated: boolean): {
  doc: MathJaxDocument;
  adaptor: ReturnType<typeof liteAdaptor>;
} {
  if (isolated) {
    return createMathJaxInstance();
  }
  if (cachedDoc && cachedAdaptor) {
    return { doc: cachedDoc, adaptor: cachedAdaptor };
  }
  const inst = createMathJaxInstance();
  cachedDoc = inst.doc;
  cachedAdaptor = inst.adaptor;
  return inst;
}

function sanitizeMathJaxSvg(rawSvg: string): string | null {
  if (!rawSvg || UNSAFE_SVG_MARKUP_RE.test(rawSvg)) {
    return null;
  }
  const vaMatch = ROOT_VERTICAL_ALIGN_RE.exec(rawSvg);
  const safeVerticalAlign = vaMatch?.[2] ?? null;

  if (typeof window !== "undefined" && typeof DOMParser !== "undefined") {
    const cleaned = sanitizeSvg(rawSvg, { maxBytes: 262_144 });
    if (!cleaned || UNSAFE_SVG_MARKUP_RE.test(cleaned)) {
      return null;
    }
    if (safeVerticalAlign && !/\bstyle=/.test(cleaned.slice(0, cleaned.indexOf(">") + 1))) {
      return cleaned.replace(
        /^<svg\b/,
        `<svg style="vertical-align:${safeVerticalAlign}"`,
      );
    }
    return cleaned;
  }
  return rawSvg;
}

/**
 * Attempt to render a KaTeX-failed TeX expression via offline MathJax SVG.
 * Returns a clean, sanitized self-contained `<svg>...</svg>` HTML string on success,
 * or `null` if MathJax rejects the syntax or output fails sanitization (so Layer 3
 * displays the calm warm-paper LaTeX source card).
 */
export function renderMathJaxFallbackSvg(
  tex: string,
  display: boolean,
): string | null {
  const trimmed = tex.trim();
  if (!trimmed) return null;

  const isolated = MACRO_MUTATION_RE.test(trimmed);
  const cacheKey = `${display ? "D" : "I"}:${trimmed}`;
  if (!isolated && svgCache.has(cacheKey)) {
    return svgCache.get(cacheKey) ?? null;
  }

  let result: string | null = null;
  try {
    const { doc, adaptor } = getMathJaxInstance(isolated);
    const node = doc.convert(trimmed, { display });
    const outer = adaptor.outerHTML(node);
    // Reject any MathJax error box or empty output
    if (
      outer &&
      outer.includes("<svg") &&
      !outer.includes('data-mml-node="merror"') &&
      !outer.includes("mjx-merror")
    ) {
      const svgMatch = outer.match(/<svg[\s\S]*<\/svg>/i);
      result = svgMatch ? sanitizeMathJaxSvg(svgMatch[0]) : null;
    }
  } catch {
    result = null;
  }

  if (!isolated) {
    if (svgCache.size >= MAX_CACHE_ENTRIES) {
      const firstKey = svgCache.keys().next().value;
      if (firstKey !== undefined) svgCache.delete(firstKey);
    }
    svgCache.set(cacheKey, result);
  }
  return result;
}
