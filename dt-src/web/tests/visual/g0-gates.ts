import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { expect, type Frame, type Page } from "@playwright/test";

let cachedAxeCorePath: string | null = null;

export function resolveAxeCorePath(): string {
  if (cachedAxeCorePath) return cachedAxeCorePath;
  const anchorCandidates = [
    typeof __filename === "string" ? __filename : "",
    path.resolve(process.cwd(), "package.json"),
    path.resolve(process.cwd(), "dt-src/web/package.json"),
  ].filter((candidate) => Boolean(candidate) && fs.existsSync(candidate));

  for (const anchor of anchorCandidates) {
    try {
      const resolved = createRequire(anchor).resolve("axe-core");
      cachedAxeCorePath = resolved;
      return resolved;
    } catch {
      // Try next anchor candidate
    }
  }
  throw new Error("Could not resolve axe-core from dt-src/web/node_modules");
}

/**
 * Upgraded G0 raw-LaTeX detection regex:
 * - `\command` (2+ ASCII letters, e.g. `\frac`, `\text`, `\alpha`)
 * - `$...$` (inline paired dollars without leading whitespace)
 * - `^{` or `_{` (unrendered TeX super/subscripts)
 */
export const G0_RAW_LATEX_RE = /\\[a-zA-Z]{2,}|\$[^$\s][^$]*\$|\^\{|_\{/;

const KATEX_SKIP_SELECTOR = [
  "code",
  "pre",
  "script",
  "style",
  "noscript",
  "textarea",
  "input",
  "svg",
  ".katex-mathml",
  ".katex-html",
  "[aria-hidden='true']",
  "[hidden]",
].join(",");

function isBenignFrameAccessError(err: unknown): boolean {
  const msg = err instanceof Error ? err.message : String(err);
  return (
    /Frame was detached/i.test(msg) ||
    /Execution context was destroyed/i.test(msg) ||
    /Target page, context or browser has been closed/i.test(msg) ||
    /Cannot find context with specified id/i.test(msg)
  );
}

/**
 * Hard Gate 1 & 3: Assert zero `.katex-error` nodes, zero MathErrorRescueCard /
 * visible `"LaTeX 源码"` fallbacks, zero visible raw LaTeX leaks, and zero visible
 * paired `**...**` bare markdown leaks across ALL frames `[page.mainFrame(), ...page.frames()]`
 * (including `about:srcdoc` sandboxed iframes).
 */
export async function assertCleanKatexDom(
  page: Page,
  contextLabel = "page",
): Promise<void> {
  const frames: Frame[] = Array.from(
    new Set([page.mainFrame(), ...page.frames()]),
  );
  const allKatexErrors: string[] = [];
  const allRescueCards: string[] = [];
  const allLatexSourceLabels: string[] = [];
  const allLeaks: string[] = [];
  const allBoldMarkdownLeaks: string[] = [];

  for (let frameIdx = 0; frameIdx < frames.length; frameIdx += 1) {
    const frame = frames[frameIdx];
    if (frame.isDetached()) continue;
    const frameTag = frame === page.mainFrame()
      ? "main"
      : `frame[${frameIdx}:${frame.url() || "about:srcdoc"}]`;

    try {
      const frameResult = await frame.evaluate(
        ({ regexSource, skipSelector }) => {
          const rawLatexRe = new RegExp(regexSource);
          const pairedBoldRe = /\*\*[^*\n]+\*\*/;
          const katexErrorCount = document.querySelectorAll(".katex-error").length;
          const rescueCardCount = document.querySelectorAll(
            '[data-testid="math-error-rescue-card"], [data-testid="math-graceful-fallback"]',
          ).length;
          const leaks: string[] = [];
          const latexSourceLabels: string[] = [];
          const boldMarkdownLeaks: string[] = [];
          if (!document.body) {
            return {
              katexErrorCount,
              rescueCardCount,
              latexSourceLabels,
              leaks,
              boldMarkdownLeaks,
            };
          }

          const walker = document.createTreeWalker(
            document.body,
            NodeFilter.SHOW_TEXT,
          );
          let node: Node | null;
          while ((node = walker.nextNode())) {
            const value = node.textContent?.trim();
            if (!value) continue;
            const parent = node.parentElement;
            if (!parent || parent.closest(skipSelector)) continue;
            const style = getComputedStyle(parent);
            if (
              style.display === "none" ||
              style.visibility === "hidden" ||
              Number.parseFloat(style.opacity || "1") <= 0
            ) {
              continue;
            }
            const rect = parent.getBoundingClientRect();
            if (rect.width <= 0 || rect.height <= 0) continue;

            if (value.includes("LaTeX 源码")) {
              latexSourceLabels.push(`${parent.tagName.toLowerCase()}: ${value.slice(0, 120)}`);
            }
            if (rawLatexRe.test(value)) {
              leaks.push(`${parent.tagName.toLowerCase()}: ${value.slice(0, 120)}`);
            }
            const outsideInlineCode = value.replace(/`[^`\n]+`/g, "");
            if (pairedBoldRe.test(outsideInlineCode)) {
              boldMarkdownLeaks.push(`${parent.tagName.toLowerCase()}: ${value.slice(0, 120)}`);
            }
          }

          return {
            katexErrorCount,
            rescueCardCount,
            latexSourceLabels,
            leaks,
            boldMarkdownLeaks,
          };
        },
        {
          regexSource: G0_RAW_LATEX_RE.source,
          skipSelector: KATEX_SKIP_SELECTOR,
        },
      );

      if (frameResult.katexErrorCount > 0) {
        allKatexErrors.push(
          `${frameTag}: ${frameResult.katexErrorCount} .katex-error node(s)`,
        );
      }
      if (frameResult.rescueCardCount > 0) {
        allRescueCards.push(
          `${frameTag}: ${frameResult.rescueCardCount} math-error-rescue-card node(s)`,
        );
      }
      for (const hit of frameResult.latexSourceLabels) {
        allLatexSourceLabels.push(`[${frameTag}] ${hit}`);
      }
      for (const hit of frameResult.leaks) {
        allLeaks.push(`[${frameTag}] ${hit}`);
      }
      for (const hit of frameResult.boldMarkdownLeaks) {
        allBoldMarkdownLeaks.push(`[${frameTag}] ${hit}`);
      }
    } catch (err) {
      if (!isBenignFrameAccessError(err)) {
        throw err;
      }
    }
  }

  expect(
    allKatexErrors,
    `${contextLabel}: found .katex-error elements`,
  ).toEqual([]);
  expect(
    allRescueCards,
    `${contextLabel}: found MathErrorRescueCard elements`,
  ).toEqual([]);
  expect(
    allLatexSourceLabels,
    `${contextLabel}: visible "LaTeX 源码" fallback text leaked into DOM`,
  ).toEqual([]);
  expect(
    allLeaks,
    `${contextLabel}: visible raw LaTeX leaked into DOM`,
  ).toEqual([]);
  expect(
    allBoldMarkdownLeaks,
    `${contextLabel}: visible paired **...** bare markdown leaked into DOM`,
  ).toEqual([]);
}

interface AxeRunViolationNode {
  html: string;
  target: string[];
  failureSummary?: string;
}

interface AxeRunViolation {
  id: string;
  impact?: string | null;
  help: string;
  nodes: AxeRunViolationNode[];
}

interface AxeRunResult {
  violations: AxeRunViolation[];
}

async function runAxeContrastInFrame(frame: Frame, axePath: string): Promise<AxeRunViolation[]> {
  const hasBodyContent = await frame.evaluate(() => {
    if (!document.body) return false;
    return (document.body.innerText || "").trim().length > 0;
  });
  if (!hasBodyContent) return [];

  const hasAxe = await frame.evaluate(() =>
    Boolean((window as unknown as { axe?: unknown }).axe),
  );
  if (!hasAxe) {
    await frame.addScriptTag({ path: axePath });
  }

  const result = await frame.evaluate(async () => {
    const axeGlobal = (
      window as unknown as {
        axe: {
          run: (
            ctx: Document,
            opts: { runOnly: { type: "rule"; values: string[] } },
          ) => Promise<AxeRunResult>;
        };
      }
    ).axe;
    return axeGlobal.run(document, {
      runOnly: { type: "rule", values: ["color-contrast"] },
    });
  });
  return result.violations ?? [];
}

/**
 * Hard Gate 2: Inject `axe-core` (resolved via `createRequire`) and assert
 * 0 WCAG AA `color-contrast` violations.
 */
export async function assertAxeContrastZeroViolations(
  page: Page,
  contextLabel = "page",
  options: { includeFrames?: boolean } = {},
): Promise<void> {
  const axePath = resolveAxeCorePath();
  const includeFrames = options.includeFrames ?? true;
  const frames: Frame[] = includeFrames
    ? Array.from(new Set([page.mainFrame(), ...page.frames()]))
    : [page.mainFrame()];

  const formattedViolations: string[] = [];

  for (let frameIdx = 0; frameIdx < frames.length; frameIdx += 1) {
    const frame = frames[frameIdx];
    if (frame.isDetached()) continue;
    const frameTag = frame === page.mainFrame()
      ? "main"
      : `frame[${frameIdx}:${frame.url() || "about:srcdoc"}]`;

    try {
      const violations = await runAxeContrastInFrame(frame, axePath);
      for (const violation of violations) {
        for (const node of violation.nodes) {
          formattedViolations.push(
            `[${frameTag}] ${violation.id} (${violation.impact ?? "unknown"}): ${node.target.join(" ")} | ${node.failureSummary ?? violation.help} | ${node.html.slice(0, 140)}`,
          );
        }
      }
    } catch (err) {
      if (!isBenignFrameAccessError(err)) {
        // Sandboxed iframes with strict CSP or opaque origin may block script injection;
        // main frame failures must always surface.
        if (frame === page.mainFrame()) {
          throw err;
        }
      }
    }
  }

  expect(
    formattedViolations,
    `${contextLabel}: WCAG AA color-contrast violations detected`,
  ).toEqual([]);
}

/**
 * Geometry Gate A: Home composer bottom edge <= viewport.height (above the fold).
 */
export async function assertHomeComposerWithinViewport(
  page: Page,
  contextLabel = "home",
): Promise<void> {
  const result = await page.evaluate(() => {
    const viewportHeight = window.innerHeight;
    const candidates = [
      ...document.querySelectorAll<HTMLElement>(".dt-composer-surface"),
      ...document.querySelectorAll<HTMLElement>("main textarea, [data-testid*='composer']"),
    ];
    const visible = candidates.find((el) => {
      const cs = getComputedStyle(el);
      if (cs.display === "none" || cs.visibility === "hidden") return false;
      const rect = el.getBoundingClientRect();
      return rect.width > 0 && rect.height > 0;
    });
    if (!visible) {
      return { found: false as const, viewportHeight, top: 0, bottom: 0 };
    }
    const rect = visible.getBoundingClientRect();
    return {
      found: true as const,
      viewportHeight,
      top: rect.top,
      bottom: rect.bottom,
    };
  });

  expect(result.found, `${contextLabel}: visible home composer not found`).toBe(
    true,
  );
  expect(
    result.top,
    `${contextLabel}: home composer top (${result.top}) should be >= 0`,
  ).toBeGreaterThanOrEqual(0);
  expect(
    result.bottom,
    `${contextLabel}: home composer bottom (${result.bottom.toFixed(1)}px) exceeds viewport height (${result.viewportHeight}px)`,
  ).toBeLessThanOrEqual(result.viewportHeight);
}

/**
 * Geometry Gate B: Whiteboard chart/anatomy card headings width >= 160px.
 */
export async function assertWhiteboardChartHeadingsWidth(
  page: Page,
  contextLabel = "whiteboard",
  minWidthPx = 160,
  options: { requireCharts?: boolean } = {},
): Promise<void> {
  const result = await page.evaluate(
    ({ floor }) => {
      const cards = [
        ...document.querySelectorAll<HTMLElement>('[data-testid^="wb-chart-"]'),
      ].filter((card) => {
        const cs = getComputedStyle(card);
        if (cs.display === "none" || cs.visibility === "hidden") return false;
        const rect = card.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
      });

      const failures: string[] = [];
      let checkedHeadings = 0;

      for (const card of cards) {
        const cardId = card.dataset.testid || "wb-chart";
        const heading =
          card.querySelector<HTMLElement>('[data-testid="wb-chart-title"]') ||
          card.querySelector<HTMLElement>("h2, h3, [data-wb-chart-heading]");
        if (!heading) continue;
        const cs = getComputedStyle(heading);
        if (cs.display === "none" || cs.visibility === "hidden") continue;
        const rect = heading.getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0) continue;
        checkedHeadings += 1;
        if (rect.width < floor) {
          failures.push(
            `${cardId} heading "${(heading.textContent || "").trim().slice(0, 40)}" width ${rect.width.toFixed(1)}px < ${floor}px`,
          );
        }
      }

      return { cardCount: cards.length, checkedHeadings, failures };
    },
    { floor: minWidthPx },
  );

  if (options.requireCharts) {
    expect(
      result.cardCount,
      `${contextLabel}: expected at least one visible whiteboard chart card`,
    ).toBeGreaterThan(0);
    expect(
      result.checkedHeadings,
      `${contextLabel}: expected at least one visible whiteboard chart heading`,
    ).toBeGreaterThan(0);
  }
  expect(
    result.failures,
    `${contextLabel}: whiteboard chart heading width violation`,
  ).toEqual([]);
}

/**
 * Geometry Gate C: Topbar breadcrumb `.dt-page-bar-instance` width >= 60px
 * and `rect.right <= adjacentControl.left` (no overlap with `showSubjectFocus`).
 */
export async function assertTopbarBreadcrumbNoOverlap(
  page: Page,
  contextLabel = "topbar",
  minWidthPx = 60,
): Promise<void> {
  const result = await page.evaluate(
    ({ floor }) => {
      const failures: string[] = [];
      const instanceEl = document.querySelector<HTMLElement>(".dt-page-bar-instance");
      const subjectFocusEl = document.querySelector<HTMLElement>(
        '[data-testid="header-subject-focus-trigger"]',
      );

      const isVisibleBox = (el: HTMLElement | null): DOMRect | null => {
        if (!el) return null;
        const cs = getComputedStyle(el);
        if (cs.display === "none" || cs.visibility === "hidden") return null;
        const rect = el.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0 ? rect : null;
      };

      const instanceRect = isVisibleBox(instanceEl);
      const instanceText = (instanceEl?.textContent || "").trim();
      if (instanceEl && instanceText.length > 0) {
        if (!instanceRect) {
          failures.push(".dt-page-bar-instance has text but zero bounding box");
        } else if (instanceRect.width < floor) {
          failures.push(
            `.dt-page-bar-instance "${instanceText.slice(0, 40)}" width ${instanceRect.width.toFixed(1)}px < ${floor}px`,
          );
        }
      }

      const focusRect = isVisibleBox(subjectFocusEl);
      if (focusRect) {
        if (instanceRect && instanceRect.right > focusRect.left + 0.5) {
          failures.push(
            `.dt-page-bar-instance right (${instanceRect.right.toFixed(1)}) overlaps showSubjectFocus left (${focusRect.left.toFixed(1)})`,
          );
        }
        const crumbContainer = instanceEl?.parentElement ?? null;
        const crumbRect = isVisibleBox(crumbContainer);
        if (crumbRect && crumbRect.right > focusRect.left + 0.5) {
          failures.push(
            `breadcrumb container right (${crumbRect.right.toFixed(1)}) overlaps showSubjectFocus left (${focusRect.left.toFixed(1)})`,
          );
        }
      }

      return failures;
    },
    { floor: minWidthPx },
  );

  expect(
    result,
    `${contextLabel}: topbar breadcrumb geometry/overlap violation`,
  ).toEqual([]);
}

/**
 * Geometry Gate D: PDF body `.dt-pdf-page` visible area is not covered/occluded
 * by sidebars, drawers, or toolbars.
 */
export async function assertPdfBodyNotOccluded(
  page: Page,
  contextLabel = "pdf-reader",
  minVisibleRatio = 0.95,
): Promise<void> {
  const result = await page.evaluate(
    ({ minRatio }) => {
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const pages = [...document.querySelectorAll<HTMLElement>(".dt-pdf-page")];
      const target = pages.find((el) => {
        const cs = getComputedStyle(el);
        if (cs.display === "none" || cs.visibility === "hidden") return false;
        const r = el.getBoundingClientRect();
        if (r.width <= 0 || r.height <= 0) return false;
        const visW = Math.min(r.right, vw) - Math.max(r.left, 0);
        const visH = Math.min(r.bottom, vh) - Math.max(r.top, 0);
        return visW > 20 && visH > 20;
      });

      if (!target) {
        return {
          found: false as const,
          uncoveredRatio: 0,
          occluders: [] as string[],
        };
      }

      const pr = target.getBoundingClientRect();
      const visLeft = Math.max(0, pr.left);
      const visTop = Math.max(0, pr.top);
      const visRight = Math.min(vw, pr.right);
      const visBottom = Math.min(vh, pr.bottom);
      const visWidth = Math.max(0, visRight - visLeft);
      const visHeight = Math.max(0, visBottom - visTop);
      const visArea = visWidth * visHeight;
      if (visArea <= 0) {
        return {
          found: false as const,
          uncoveredRatio: 0,
          occluders: [] as string[],
        };
      }

      const candidateSelectors = [
        "aside",
        "[role='complementary']",
        "[role='dialog']",
        ".dt-page-bar",
        "[data-reading-toolbar]",
        "[data-testid*='companion']",
        "[data-testid*='navigator']",
      ].join(",");

      const occluderCandidates = new Set<HTMLElement>([
        ...document.querySelectorAll<HTMLElement>(candidateSelectors),
      ]);
      for (const el of document.querySelectorAll<HTMLElement>("div, nav, section")) {
        const pos = getComputedStyle(el).position;
        if (pos === "fixed" || pos === "absolute") {
          occluderCandidates.add(el);
        }
      }

      const overlapRects: Array<{
        left: number;
        top: number;
        right: number;
        bottom: number;
        label: string;
      }> = [];

      for (const el of occluderCandidates) {
        if (el === target || target.contains(el) || el.contains(target)) continue;
        const cs = getComputedStyle(el);
        if (
          cs.display === "none" ||
          cs.visibility === "hidden" ||
          cs.pointerEvents === "none" ||
          Number.parseFloat(cs.opacity || "1") <= 0.05
        ) {
          continue;
        }
        // Ignore transparent full-screen backdrop scrims without solid fill if not an actual panel,
        // or keep solid panels / drawers / toolbars that obscure text.
        const r = el.getBoundingClientRect();
        if (r.width <= 0 || r.height <= 0) continue;
        const oLeft = Math.max(visLeft, r.left);
        const oTop = Math.max(visTop, r.top);
        const oRight = Math.min(visRight, r.right);
        const oBottom = Math.min(visBottom, r.bottom);
        if (oRight - oLeft > 2 && oBottom - oTop > 2) {
          // Only count elements that actually paint a background or contain visible content
          const bg = cs.backgroundColor;
          const hasBg = bg && bg !== "rgba(0, 0, 0, 0)" && bg !== "transparent";
          const hasText = (el.innerText || "").trim().length > 0;
          if (!hasBg && !hasText) continue;
          const label =
            el.dataset.testid ||
            `${el.tagName.toLowerCase()}${el.className && typeof el.className === "string" ? "." + el.className.trim().split(/\s+/).slice(0, 2).join(".") : ""}`;
          overlapRects.push({
            left: oLeft,
            top: oTop,
            right: oRight,
            bottom: oBottom,
            label: `${label} (${Math.round(oRight - oLeft)}x${Math.round(oBottom - oTop)})`,
          });
        }
      }

      // Compute exact union area of overlapping rects using coordinate compression
      let occludedArea = 0;
      if (overlapRects.length > 0) {
        const xs = Array.from(
          new Set(overlapRects.flatMap((o) => [o.left, o.right])),
        ).sort((a, b) => a - b);
        const ys = Array.from(
          new Set(overlapRects.flatMap((o) => [o.top, o.bottom])),
        ).sort((a, b) => a - b);
        for (let xi = 0; xi < xs.length - 1; xi += 1) {
          const cx = (xs[xi] + xs[xi + 1]) / 2;
          const dx = xs[xi + 1] - xs[xi];
          if (dx <= 0) continue;
          for (let yi = 0; yi < ys.length - 1; yi += 1) {
            const cy = (ys[yi] + ys[yi + 1]) / 2;
            const dy = ys[yi + 1] - ys[yi];
            if (dy <= 0) continue;
            if (
              overlapRects.some(
                (o) => cx >= o.left && cx <= o.right && cy >= o.top && cy <= o.bottom,
              )
            ) {
              occludedArea += dx * dy;
            }
          }
        }
      }

      const uncoveredRatio = Math.max(0, 1 - occludedArea / visArea);
      return {
        found: true as const,
        uncoveredRatio,
        minRatio,
        occluders: overlapRects.map((o) => o.label),
      };
    },
    { minRatio: minVisibleRatio },
  );

  expect(result.found, `${contextLabel}: visible .dt-pdf-page not found`).toBe(
    true,
  );
  expect(
    result.uncoveredRatio,
    `${contextLabel}: .dt-pdf-page visible coverage ${(result.uncoveredRatio * 100).toFixed(1)}% < ${(minVisibleRatio * 100).toFixed(0)}%; occluders: ${result.occluders.join(", ")}`,
  ).toBeGreaterThanOrEqual(minVisibleRatio);
}

export type HttpAllowlistRule =
  | string
  | RegExp
  | ((url: string, status: number, method: string) => boolean);

export interface UnexpectedHttpError {
  url: string;
  status: number;
  method: string;
}

/**
 * Geometry / Network Gate E: Collect unexpected 4xx/5xx HTTP responses.
 */
export function attachUnexpectedHttpErrorGuard(
  page: Page,
  options: { allowlist?: HttpAllowlistRule[] } = {},
): {
  getErrors: () => UnexpectedHttpError[];
  clear: () => void;
  assertZeroErrors: (contextLabel?: string) => void;
} {
  const allowlist = options.allowlist ?? [];
  const errors: UnexpectedHttpError[] = [];

  const isAllowed = (url: string, status: number, method: string) =>
    allowlist.some((rule) => {
      if (typeof rule === "string") return url.includes(rule);
      if (rule instanceof RegExp) return rule.test(url);
      return rule(url, status, method);
    });

  page.on("response", (response) => {
    const status = response.status();
    if (status < 400) return;
    const req = response.request();
    const url = response.url();
    const method = req.method();
    if (isAllowed(url, status, method)) return;
    errors.push({ url, status, method });
  });

  return {
    getErrors: () => [...errors],
    clear: () => {
      errors.length = 0;
    },
    assertZeroErrors: (contextLabel = "page") => {
      expect(
        errors.map((e) => `${e.status} ${e.method} ${e.url}`),
        `${contextLabel}: unexpected 4xx/5xx HTTP responses detected`,
      ).toEqual([]);
    },
  };
}

export interface G0RatchetMetrics {
  svgGeorgiaOldStyleNumerals: number;
  svgChinesePseudoItalic: number;
  svgFlatSubscripts: number;
  svgTextPrimitiveOverlapGt2Px: number;
  chemKatexItalicElements: number;
}

export interface G0RatchetScanResult {
  metrics: G0RatchetMetrics;
  samples: Record<keyof G0RatchetMetrics, string[]>;
}

export const G0_RATCHET_REFERENCE_BASELINES: Readonly<G0RatchetMetrics> = {
  svgGeorgiaOldStyleNumerals: 0,
  svgChinesePseudoItalic: 0,
  svgFlatSubscripts: 0,
  svgTextPrimitiveOverlapGt2Px: 0,
  chemKatexItalicElements: 0,
};

const CHEM_ELEMENT_RE =
  /^(?:H|He|Li|Be|B|C|N|O|F|Ne|Na|Mg|Al|Si|P|S|Cl|Ar|K|Ca|Sc|Ti|V|Cr|Mn|Fe|Co|Ni|Cu|Zn|Ga|Ge|As|Se|Br|Kr|Rb|Sr|Y|Zr|Nb|Mo|Tc|Ru|Rh|Pd|Ag|Cd|In|Sn|Sb|Te|I|Xe|Cs|Ba|La|Ce|Pt|Au|Hg|Tl|Pb|Bi|U)$/;

const CHEM_TWO_LETTER_ELEMENTS = new Set([
  "He", "Li", "Be", "Ne", "Na", "Mg", "Al", "Si", "Cl", "Ar", "Ca", "Sc",
  "Ti", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Ga", "Ge", "As", "Se",
  "Br", "Kr", "Rb", "Sr", "Zr", "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag",
  "Cd", "In", "Sn", "Sb", "Te", "Xe", "Cs", "Ba", "La", "Ce", "Pt", "Au",
  "Hg", "Tl", "Pb", "Bi",
]);

const CHEM_MULTI_LETTER_SPECIES_PREFIXES = [
  "OH", "CO", "NO", "SO", "NH", "CH", "CN", "HF", "HCl", "HBr", "HI",
  "HCN", "NaOH", "KOH", "HNO", "H2O", "CO2", "SO2", "NO2", "NH3", "CH4",
  "FeCl", "NaCl", "KCl", "CaO", "CuO", "MgO", "ZnO", "Al2O3", "Fe2O3",
  "H2SO4", "Na2O2", "CaCO3", "Na2CO3", "NaHCO3", "KMnO4", "KClO3", "BaSO4", "AgCl",
];

const IUPAC_ISOLATED_VARS = new Set(["c", "n", "V", "m", "M", "T", "p", "I"]);
const IUPAC_DELTA_VARS = new Set(["H", "S", "G", "U", "T", "n", "p", "V"]);
const IUPAC_K_SUBSCRIPTS = new Set(["w", "a", "b", "h", "c", "p", "sp", "eq"]);

/**
 * Ratchet Metric Collector (Wave A measures & records baseline JSON; Wave B upgrades to hard gate):
 * 1. SVG <text>/<tspan> with Georgia + digits without `lining-nums`
 * 2. SVG <text>/<tspan> with CJK chars + `font-style: italic`
 * 3. SVG <text> flat subscripts (`_`/`^` or un-tspan'd letter+digit like `R1`/`Q1`)
 * 4. SVG <text> overlapping primitives (`line`/`path`/`polygon`/`rect`/`circle`) by > 2px
 * 5. Chemistry (`h_chem`/`j_chem`) `.katex .mord.mathnormal` italic element symbols inside
 *    chemistry lesson/card content containers (excluding nav rails / study-outline and
 *    distinguishing chemical formulas/species/equations from isolated IUPAC variables)
 */
export async function collectRatchetMetrics(
  page: Page,
  options: { isChemistry?: boolean } = {},
): Promise<G0RatchetScanResult> {
  const isChemistry = options.isChemistry ?? false;
  const frames = Array.from(new Set([page.mainFrame(), ...page.frames()]));

  const totals: G0RatchetMetrics = {
    svgGeorgiaOldStyleNumerals: 0,
    svgChinesePseudoItalic: 0,
    svgFlatSubscripts: 0,
    svgTextPrimitiveOverlapGt2Px: 0,
    chemKatexItalicElements: 0,
  };
  const samples: Record<keyof G0RatchetMetrics, string[]> = {
    svgGeorgiaOldStyleNumerals: [],
    svgChinesePseudoItalic: [],
    svgFlatSubscripts: [],
    svgTextPrimitiveOverlapGt2Px: [],
    chemKatexItalicElements: [],
  };

  for (const frame of frames) {
    if (frame.isDetached()) continue;
    try {
      const res = await frame.evaluate(
        ({
          checkChem,
          chemRegexSource,
          twoLetterList,
          multiSpeciesList,
          iupacIsolatedList,
          iupacDeltaList,
          iupacKSubList,
        }) => {
          const chemRe = new RegExp(chemRegexSource);
          const twoLetterSet = new Set(twoLetterList);
          const iupacIsolatedSet = new Set(iupacIsolatedList);
          const iupacDeltaSet = new Set(iupacDeltaList);
          const iupacKSubSet = new Set(iupacKSubList);
          const cjkRe = /[\u4e00-\u9fff]/;
          const digitRe = /\d/;
          const flatSubTokenRe = /(?:^|[^A-Za-z0-9])([A-Za-z]\d{1,2})(?![A-Za-z0-9])/;
          const rawSubOrSupRe = /[_^]/;

          const counts = {
            svgGeorgiaOldStyleNumerals: 0,
            svgChinesePseudoItalic: 0,
            svgFlatSubscripts: 0,
            svgTextPrimitiveOverlapGt2Px: 0,
            chemKatexItalicElements: 0,
          };
          const hits: Record<keyof typeof counts, string[]> = {
            svgGeorgiaOldStyleNumerals: [],
            svgChinesePseudoItalic: [],
            svgFlatSubscripts: [],
            svgTextPrimitiveOverlapGt2Px: [],
            chemKatexItalicElements: [],
          };

          const svgs = [...document.querySelectorAll<SVGSVGElement>("svg")].filter(
            (svg) => {
              if (svg.hasAttribute("data-lucern-defs")) return false;
              if (svg.closest("defs, marker, symbol, clipPath, mask, pattern")) {
                return false;
              }
              const cs = getComputedStyle(svg);
              if (cs.display === "none" || cs.visibility === "hidden") return false;
              const r = svg.getBoundingClientRect();
              return r.width > 0 && r.height > 0;
            },
          );

          for (const svg of svgs) {
            const textNodes = [
              ...svg.querySelectorAll<SVGTextElement>("text"),
            ].filter((t) => {
              const txt = (t.textContent || "").trim();
              if (!txt) return false;
              const cs = getComputedStyle(t);
              if (cs.display === "none" || cs.visibility === "hidden") return false;
              const r = t.getBoundingClientRect();
              return r.width > 0 && r.height > 0;
            });

            // Check Georgia old-style numerals & CJK pseudo-italic across text + tspan
            const typoEls = [
              ...svg.querySelectorAll<SVGTextContentElement>("text, tspan"),
            ].filter((el) => {
              const cs = getComputedStyle(el);
              if (cs.display === "none" || cs.visibility === "hidden") return false;
              const r = el.getBoundingClientRect();
              return r.width > 0 && r.height > 0;
            });

            for (const el of typoEls) {
              // Use direct text content for <text> with children so parent+child aren't double-counted
              const directText =
                el.tagName.toLowerCase() === "text" &&
                el.querySelector("tspan") !== null
                  ? [...el.childNodes]
                      .filter((n) => n.nodeType === Node.TEXT_NODE)
                      .map((n) => n.textContent || "")
                      .join("")
                      .trim()
                  : (el.textContent || "").trim();
              if (!directText) continue;

              const cs = getComputedStyle(el);
              const fontFamily = cs.fontFamily || "";
              const fontVariantNumeric =
                cs.fontVariantNumeric ||
                el.getAttribute("font-variant-numeric") ||
                "";
              if (
                /georgia/i.test(fontFamily) &&
                digitRe.test(directText) &&
                !/lining-nums/i.test(fontVariantNumeric)
              ) {
                counts.svgGeorgiaOldStyleNumerals += 1;
                if (hits.svgGeorgiaOldStyleNumerals.length < 10) {
                  hits.svgGeorgiaOldStyleNumerals.push(directText.slice(0, 40));
                }
              }

              if (
                cjkRe.test(directText) &&
                (cs.fontStyle === "italic" || cs.fontStyle === "oblique")
              ) {
                counts.svgChinesePseudoItalic += 1;
                if (hits.svgChinesePseudoItalic.length < 10) {
                  hits.svgChinesePseudoItalic.push(directText.slice(0, 40));
                }
              }
            }

            // Check flat subscripts on <text> (inspecting un-subscripted runs individually
            // so a sibling superscript/reset <tspan dy> like `e⁻` does not hide flat formulas)
            const diatomicSet = new Set(["H2", "O2", "N2", "Cl2", "Br2", "I2", "F2", "O3", "P4", "S8"]);
            const isFlatChemFormulaRun = (runText: string): boolean => {
              const candidateRe = /(?<![A-Za-z0-9])(?:\d*\s*)?((?:[A-Z][a-z]?\d*|\([A-Za-z0-9]+\)\d*)+)(?![A-Za-z0-9])/g;
              let m: RegExpExecArray | null;
              while ((m = candidateRe.exec(runText)) !== null) {
                const rawFormula = m[1].replace(/^\d+/, "");
                if (!/\d/.test(rawFormula)) continue;
                if (diatomicSet.has(rawFormula)) return true;

                let pos = 0;
                let elemCount = 0;
                let valid = true;
                const segRe = /(\(([A-Za-z0-9]+)\)(\d*)|([A-Z][a-z]?)(\d*))/g;
                let sm: RegExpExecArray | null;
                while ((sm = segRe.exec(rawFormula)) !== null) {
                  if (sm.index !== pos) {
                    valid = false;
                    break;
                  }
                  pos = sm.index + sm[0].length;
                  if (sm[2]) {
                    let innerPos = 0;
                    const innerRe = /([A-Z][a-z]?)(\d*)/g;
                    let im: RegExpExecArray | null;
                    while ((im = innerRe.exec(sm[2])) !== null) {
                      if (im.index !== innerPos || !chemRe.test(im[1])) {
                        valid = false;
                        break;
                      }
                      innerPos = im.index + im[0].length;
                      elemCount += 1;
                    }
                    if (!valid || innerPos !== sm[2].length) {
                      valid = false;
                      break;
                    }
                  } else if (sm[4]) {
                    if (!chemRe.test(sm[4])) {
                      valid = false;
                      break;
                    }
                    elemCount += 1;
                  }
                }
                if (valid && pos === rawFormula.length && elemCount >= 2) {
                  return true;
                }
              }
              return false;
            };

            const isSubOrSupTspan = (sp: SVGTSpanElement, parentSize: number): boolean => {
              const spDy = Number.parseFloat(sp.getAttribute("dy") || "0");
              const spBaseline =
                sp.getAttribute("baseline-shift") ||
                getComputedStyle(sp).baselineShift;
              const spSize = Number.parseFloat(getComputedStyle(sp).fontSize);
              const txt = (sp.textContent || "").trim();
              if (spBaseline === "sub" || spBaseline === "super") return true;
              if (Number.isFinite(parentSize) && Number.isFinite(spSize) && spSize < parentSize * 0.85) {
                return true;
              }
              if (spDy < 0) return true;
              if (spDy > 0 && (/^[\d+\-−]+$/.test(txt) || txt === "" || txt === "\u200b")) {
                return true;
              }
              return false;
            };

            for (const t of textNodes) {
              const fullText = (t.textContent || "").trim();
              const parentSize = Number.parseFloat(getComputedStyle(t).fontSize);
              const unsubscriptedRuns: string[] = [];
              for (const child of t.childNodes) {
                if (child.nodeType === Node.TEXT_NODE) {
                  const val = child.textContent || "";
                  if (val.trim()) unsubscriptedRuns.push(val);
                } else if (
                  child.nodeType === Node.ELEMENT_NODE &&
                  (child as Element).tagName.toLowerCase() === "tspan"
                ) {
                  const sp = child as SVGTSpanElement;
                  if (!isSubOrSupTspan(sp, parentSize)) {
                    const val = sp.textContent || "";
                    if (val.trim()) unsubscriptedRuns.push(val);
                  }
                }
              }
              const joinedUnsubscripted = unsubscriptedRuns.join(" ").trim();
              if (
                rawSubOrSupRe.test(fullText) ||
                (joinedUnsubscripted &&
                  (flatSubTokenRe.test(joinedUnsubscripted) ||
                    isFlatChemFormulaRun(joinedUnsubscripted)))
              ) {
                counts.svgFlatSubscripts += 1;
                if (hits.svgFlatSubscripts.length < 10) {
                  hits.svgFlatSubscripts.push(fullText.slice(0, 40));
                }
              }
            }

            // Check text vs primitives exact geometry / bounding box overlap > 2px
            const isZeroPaint = (val: string): boolean => {
              const s = (val || "").trim().toLowerCase();
              if (!s || s === "none" || s === "transparent") return true;
              const rgbaMatch = s.match(
                /rgba\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*([0-9.]+)\s*\)/,
              );
              return Boolean(
                rgbaMatch && Number.parseFloat(rgbaMatch[1]) <= 0.01,
              );
            };
            const getFillAlpha = (cs: CSSStyleDeclaration): number => {
              if (isZeroPaint(cs.fill)) return 0;
              const s = (cs.fill || "").trim().toLowerCase();
              const op = Number.parseFloat(cs.fillOpacity || "1");
              const baseOp = Number.isFinite(op) ? op : 1;
              const rgbaMatch = s.match(
                /rgba\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*([0-9.]+)\s*\)/,
              );
              const rgbaAlpha = rgbaMatch ? Number.parseFloat(rgbaMatch[1]) : 1;
              return baseOp * (Number.isFinite(rgbaAlpha) ? rgbaAlpha : 1);
            };

            const primitives = [
              ...svg.querySelectorAll<SVGGraphicsElement>(
                "line, path, polygon, rect, circle, polyline, ellipse",
              ),
            ].filter((prim) => {
              if (prim.closest("defs, marker, symbol, clipPath, mask, pattern")) {
                return false;
              }
              const cs = getComputedStyle(prim);
              if (
                cs.display === "none" ||
                cs.visibility === "hidden" ||
                Number.parseFloat(cs.opacity || "1") <= 0.02
              ) {
                return false;
              }
              const fillVisible =
                !isZeroPaint(cs.fill) &&
                Number.parseFloat(cs.fillOpacity || "1") > 0.01;
              const strokeW = Number.parseFloat(cs.strokeWidth || "1");
              const strokeVisible =
                !isZeroPaint(cs.stroke) &&
                Number.parseFloat(cs.strokeOpacity || "1") > 0.01 &&
                Number.isFinite(strokeW) &&
                strokeW > 0;
              if (!fillVisible && !strokeVisible) return false;
              const r = prim.getBoundingClientRect();
              return r.width > 0 || r.height > 0;
            });

            type ClientSeg = { x0: number; y0: number; x1: number; y1: number };
            const primSegCache = new WeakMap<SVGGraphicsElement, ClientSeg[] | null>();

            const getPrimitiveSegments = (
              prim: SVGGraphicsElement,
              tag: string,
            ): ClientSeg[] | null => {
              if (primSegCache.has(prim)) {
                return primSegCache.get(prim) ?? null;
              }
              const ctm = prim.getScreenCTM();
              if (!ctm) {
                primSegCache.set(prim, null);
                return null;
              }
              const toClient = (x: number, y: number) => {
                const pt = new DOMPoint(x, y).matrixTransform(ctm);
                return { x: pt.x, y: pt.y };
              };

              const segs: ClientSeg[] = [];
              if (tag === "line") {
                const lineEl = prim as SVGLineElement;
                const a = toClient(
                  lineEl.x1.baseVal.value,
                  lineEl.y1.baseVal.value,
                );
                const b = toClient(
                  lineEl.x2.baseVal.value,
                  lineEl.y2.baseVal.value,
                );
                segs.push({ x0: a.x, y0: a.y, x1: b.x, y1: b.y });
                primSegCache.set(prim, segs);
                return segs;
              }

              if (tag === "polyline" || tag === "polygon") {
                const polyEl = prim as SVGPolylineElement | SVGPolygonElement;
                const pts = polyEl.points;
                if (pts && pts.numberOfItems > 0) {
                  const first = toClient(pts.getItem(0).x, pts.getItem(0).y);
                  let prev = first;
                  if (pts.numberOfItems === 1) {
                    segs.push({ x0: prev.x, y0: prev.y, x1: prev.x, y1: prev.y });
                  } else {
                    for (let i = 1; i < pts.numberOfItems; i += 1) {
                      const curr = toClient(pts.getItem(i).x, pts.getItem(i).y);
                      segs.push({ x0: prev.x, y0: prev.y, x1: curr.x, y1: curr.y });
                      prev = curr;
                    }
                    if (tag === "polygon") {
                      segs.push({ x0: prev.x, y0: prev.y, x1: first.x, y1: first.y });
                    }
                  }
                  primSegCache.set(prim, segs);
                  return segs;
                }
              }

              const geom = prim as unknown as SVGGeometryElement;
              if (typeof geom.getTotalLength === "function" && typeof geom.getPointAtLength === "function") {
                const totalLen = geom.getTotalLength();
                if (!Number.isFinite(totalLen) || totalLen <= 0) {
                  primSegCache.set(prim, []);
                  return [];
                }
                const sampleCount = Math.min(
                  600,
                  Math.max(2, Math.ceil(totalLen / 2) + 1),
                );
                const step = totalLen / (sampleCount - 1);
                let prevLocal = geom.getPointAtLength(0);
                let prevClient = toClient(prevLocal.x, prevLocal.y);
                segs.push({
                  x0: prevClient.x,
                  y0: prevClient.y,
                  x1: prevClient.x,
                  y1: prevClient.y,
                });
                for (let i = 1; i < sampleCount; i += 1) {
                  const d = i === sampleCount - 1 ? totalLen : i * step;
                  const currLocal = geom.getPointAtLength(d);
                  const currClient = toClient(currLocal.x, currLocal.y);
                  const localJump = Math.hypot(
                    currLocal.x - prevLocal.x,
                    currLocal.y - prevLocal.y,
                  );
                  if (localJump <= step * 2.5 + 1.5) {
                    segs.push({
                      x0: prevClient.x,
                      y0: prevClient.y,
                      x1: currClient.x,
                      y1: currClient.y,
                    });
                  } else {
                    // Guard against multi-subpath 'M' jumps inventing phantom segments
                    segs.push({
                      x0: currClient.x,
                      y0: currClient.y,
                      x1: currClient.x,
                      y1: currClient.y,
                    });
                  }
                  prevLocal = currLocal;
                  prevClient = currClient;
                }
                primSegCache.set(prim, segs);
                return segs;
              }

              primSegCache.set(prim, null);
              return null;
            };

            const clipSegmentToRect = (
              seg: ClientSeg,
              rect: { left: number; right: number; top: number; bottom: number },
            ): { minX: number; maxX: number; minY: number; maxY: number } | null => {
              const dx = seg.x1 - seg.x0;
              const dy = seg.y1 - seg.y0;
              let t0 = 0;
              let t1 = 1;
              const checks: Array<[number, number]> = [
                [-dx, seg.x0 - rect.left],
                [dx, rect.right - seg.x0],
                [-dy, seg.y0 - rect.top],
                [dy, rect.bottom - seg.y0],
              ];
              for (const [p, q] of checks) {
                if (Math.abs(p) < 1e-9) {
                  if (q < 0) return null;
                } else {
                  const r = q / p;
                  if (p < 0) {
                    if (r > t1) return null;
                    if (r > t0) t0 = r;
                  } else {
                    if (r < t0) return null;
                    if (r < t1) t1 = r;
                  }
                }
              }
              const cx0 = seg.x0 + t0 * dx;
              const cy0 = seg.y0 + t0 * dy;
              const cx1 = seg.x0 + t1 * dx;
              const cy1 = seg.y0 + t1 * dy;
              return {
                minX: Math.min(cx0, cx1),
                maxX: Math.max(cx0, cx1),
                minY: Math.min(cy0, cy1),
                maxY: Math.max(cy0, cy1),
              };
            };

            for (const t of textNodes) {
              const tr = t.getBoundingClientRect();
              let collided = false;
              for (const prim of primitives) {
                const rawPr = prim.getBoundingClientRect();
                const tag = prim.tagName.toLowerCase();
                const primCs = getComputedStyle(prim);
                const strokeW = Number.parseFloat(primCs.strokeWidth || "1");
                const strokePad = Math.max(
                  1,
                  (Number.isFinite(strokeW) ? strokeW : 1) / 2,
                );
                const fillAlpha = getFillAlpha(primCs);
                const hasStroke =
                  !isZeroPaint(primCs.stroke) &&
                  Number.parseFloat(primCs.strokeOpacity || "1") > 0.01 &&
                  Number.isFinite(strokeW) &&
                  strokeW > 0;
                const isTranslucentWash =
                  (tag === "path" || tag === "polygon") &&
                  fillAlpha > 0 &&
                  fillAlpha <= 0.35;
                if (isTranslucentWash && !hasStroke) {
                  continue;
                }
                const useStrokeOutlineOnly =
                  tag === "line" ||
                  (tag === "polyline" && isZeroPaint(primCs.fill)) ||
                  (tag === "path" && isZeroPaint(primCs.fill)) ||
                  (isTranslucentWash && hasStroke);
                const pr = {
                  left:
                    rawPr.left -
                    (rawPr.width < 2 || useStrokeOutlineOnly ? strokePad : 0),
                  right:
                    rawPr.right +
                    (rawPr.width < 2 || useStrokeOutlineOnly ? strokePad : 0),
                  top:
                    rawPr.top -
                    (rawPr.height < 2 || useStrokeOutlineOnly ? strokePad : 0),
                  bottom:
                    rawPr.bottom +
                    (rawPr.height < 2 || useStrokeOutlineOnly ? strokePad : 0),
                };

                // Fast-path AABB reject
                const aabbOverlapW =
                  Math.min(tr.right, pr.right) - Math.max(tr.left, pr.left);
                const aabbOverlapH =
                  Math.min(tr.bottom, pr.bottom) - Math.max(tr.top, pr.top);
                if (aabbOverlapW <= 2 || aabbOverlapH <= 2) {
                  continue;
                }

                // Exact curve/segment-to-rect intersection for open stroked primitives
                // and translucent shaded paths/polygons (outline stroke only)
                if (useStrokeOutlineOnly) {
                  const segs = getPrimitiveSegments(prim, tag);
                  if (segs !== null) {
                    const expandedTr = {
                      left: tr.left - strokePad,
                      right: tr.right + strokePad,
                      top: tr.top - strokePad,
                      bottom: tr.bottom + strokePad,
                    };
                    let hitMinX = Infinity;
                    let hitMaxX = -Infinity;
                    let hitMinY = Infinity;
                    let hitMaxY = -Infinity;
                    let hasHit = false;
                    for (const seg of segs) {
                      const clipped = clipSegmentToRect(seg, expandedTr);
                      if (clipped) {
                        hasHit = true;
                        if (clipped.minX < hitMinX) hitMinX = clipped.minX;
                        if (clipped.maxX > hitMaxX) hitMaxX = clipped.maxX;
                        if (clipped.minY < hitMinY) hitMinY = clipped.minY;
                        if (clipped.maxY > hitMaxY) hitMaxY = clipped.maxY;
                      }
                    }
                    if (hasHit) {
                      const effW =
                        Math.min(tr.right, hitMaxX + strokePad) -
                        Math.max(tr.left, hitMinX - strokePad);
                      const effH =
                        Math.min(tr.bottom, hitMaxY + strokePad) -
                        Math.max(tr.top, hitMinY - strokePad);
                      if (effW > 2 && effH > 2) {
                        collided = true;
                        break;
                      }
                    }
                    continue;
                  }
                }

                // Skip container/background shapes that strictly enclose the text box
                if (
                  (tag === "rect" ||
                    tag === "polygon" ||
                    tag === "circle" ||
                    tag === "ellipse") &&
                  pr.left <= tr.left + 1 &&
                  pr.right >= tr.right - 1 &&
                  pr.top <= tr.top + 1 &&
                  pr.bottom >= tr.bottom - 1
                ) {
                  continue;
                }

                collided = true;
                break;
              }
              if (collided) {
                counts.svgTextPrimitiveOverlapGt2Px += 1;
                if (hits.svgTextPrimitiveOverlapGt2Px.length < 10) {
                  hits.svgTextPrimitiveOverlapGt2Px.push(
                    (t.textContent || "").trim().slice(0, 40),
                  );
                }
              }
            }
          }

          if (checkChem) {
            const lessonSelector = [
              '[data-testid="whiteboard-lecture-stage"]',
              '[data-testid^="wb-chart-"]',
              '[data-testid="formula-anatomy-card"]',
              '[data-testid="step-scaffold-card"]',
              '[data-testid="mastery-question-card"]',
              '[data-testid="practice-session-card"]',
              '[data-testid="practice-question-prompt"]',
              '[data-testid="practice-choice-list"]',
              '[data-testid="worked-example-ladder"]',
            ].join(",");
            const excludedSelector = [
              "nav",
              "aside",
              '[role="navigation"]',
              '[data-testid="study-outline"]',
              '[data-testid^="study-outline-"]',
              ".dt-page-bar",
            ].join(",");
            const hasLessonContainers = [
              ...document.querySelectorAll(lessonSelector),
            ].some((c) => c.querySelector(".katex") !== null);

            const katexEls = [...document.querySelectorAll<HTMLElement>(".katex")].filter(
              (kEl) => {
                if (kEl.closest(excludedSelector)) return false;
                if (hasLessonContainers && !kEl.closest(lessonSelector)) return false;
                const cs = getComputedStyle(kEl);
                if (cs.display === "none" || cs.visibility === "hidden") return false;
                const r = kEl.getBoundingClientRect();
                return r.width > 0 && r.height > 0;
              },
            );

            for (const kEl of katexEls) {
              const katexHtml = kEl.querySelector<HTMLElement>(".katex-html");
              if (!katexHtml) continue;
              const tex =
                kEl.querySelector('annotation[encoding="application/x-tex"]')
                  ?.textContent || "";
              const isChemEquation =
                /\\(?:rightarrow|rightleftharpoons|xleftarrow|xrightarrow|longrightarrow|leftrightarrow)|→|⇌|↑|↓|===/.test(
                  tex,
                );

              const mathNormals = [
                ...katexHtml.querySelectorAll<HTMLElement>(".mord.mathnormal"),
              ];
              for (const el of mathNormals) {
                if (el.closest(".msupsub")) continue;
                const sym = (el.textContent || "").trim();
                if (!/^[A-Za-z]$/.test(sym)) continue;

                // Resolve enclosing .mord slot (handles `O_2`, `K_{sp}`, `Fe^{3+}`)
                const parentMord = el.parentElement;
                const hasMsupsubSibling =
                  parentMord !== null &&
                  parentMord.classList.contains("mord") &&
                  parentMord.querySelector(":scope > .msupsub") !== null;
                const baseSlot: HTMLElement = hasMsupsubSibling
                  ? parentMord!
                  : el;
                const subSupText = hasMsupsubSibling
                  ? (
                      parentMord!.querySelector(":scope > .msupsub")?.textContent ||
                      ""
                    ).trim()
                  : "";

                // Collect contiguous letter run in parent .base (e.g. FeCl3, NaOH, CO, PV)
                const baseParent = baseSlot.parentElement;
                const siblings = baseParent
                  ? [...baseParent.children].filter(
                      (c) => !c.classList.contains("strut"),
                    )
                  : [baseSlot];
                const slotIdx = siblings.indexOf(baseSlot);
                const prevEl = slotIdx > 0 ? siblings[slotIdx - 1] : null;
                const nextEl =
                  slotIdx >= 0 && slotIdx + 1 < siblings.length
                    ? siblings[slotIdx + 1]
                    : null;

                const isLetterSlot = (node: Element | null): boolean => {
                  if (!node) return false;
                  if (node.classList.contains("mathnormal")) {
                    return /^[A-Za-z]$/.test((node.textContent || "").trim());
                  }
                  if (node.classList.contains("mord")) {
                    const mn = node.querySelector(":scope > .mord.mathnormal");
                    return (
                      mn !== null &&
                      /^[A-Za-z]$/.test((mn.textContent || "").trim())
                    );
                  }
                  return false;
                };

                const slotLetter = (node: Element): string => {
                  if (node.classList.contains("mathnormal")) {
                    return (node.textContent || "").trim();
                  }
                  return (
                    node.querySelector(":scope > .mord.mathnormal")
                      ?.textContent || ""
                  ).trim();
                };

                const slotSub = (node: Element): string =>
                  (
                    node.querySelector(":scope > .msupsub")?.textContent || ""
                  ).trim();

                // Build contiguous formula/word run around slotIdx
                let runStart = slotIdx;
                while (runStart > 0 && isLetterSlot(siblings[runStart - 1])) {
                  runStart -= 1;
                }
                let runEnd = slotIdx;
                while (
                  runEnd + 1 < siblings.length &&
                  isLetterSlot(siblings[runEnd + 1])
                ) {
                  runEnd += 1;
                }
                const runLetters =
                  slotIdx >= 0
                    ? siblings
                        .slice(runStart, runEnd + 1)
                        .map(slotLetter)
                        .join("")
                    : sym;
                const runFull =
                  slotIdx >= 0
                    ? siblings
                        .slice(runStart, runEnd + 1)
                        .map((n) => slotLetter(n) + slotSub(n))
                        .join("")
                    : sym + subSupText;

                // Exclude \Delta H / \Delta S / \Delta G / etc.
                const prevText = (prevEl?.textContent || "").trim();
                if (
                  runLetters.length === 1 &&
                  (prevText === "Δ" || prevText === "\\Delta") &&
                  iupacDeltaSet.has(sym)
                ) {
                  continue;
                }

                // Exclude K_w, K_a, K_b, K_h, K_c, K_p, K_{sp}, K_{eq}
                if (
                  runLetters === "K" &&
                  iupacKSubSet.has(subSupText.toLowerCase())
                ) {
                  continue;
                }

                // Exclude isolated IUPAC physical/thermodynamic variables (c, n, V, m, M, T, p, I)
                const hasNumericOrIonSub =
                  /\d/.test(subSupText) || /[+-]$/.test(subSupText);
                if (
                  runLetters.length === 1 &&
                  iupacIsolatedSet.has(sym) &&
                  !hasNumericOrIonSub &&
                  !isChemEquation
                ) {
                  continue;
                }

                // Multi-letter run check (e.g. Fe, Cl, NaOH, HCl, FeCl3, vs algebraic PV / nRT)
                const hasAdjacentLetters = runLetters.length >= 2;
                const matchesTwoLetterEl = [...twoLetterSet].some((elSym) =>
                  runLetters.includes(elSym),
                );
                const matchesKnownSpecies = multiSpeciesList.some((sp) =>
                  runFull.includes(sp),
                );
                const runHasDigitOrIon =
                  /\d/.test(runFull) || /[+-]/.test(runFull);

                // Check if isolated 2-letter uppercase algebraic product (e.g. PV, CV, IV) without digit/ion/equation
                if (
                  hasAdjacentLetters &&
                  !matchesTwoLetterEl &&
                  !matchesKnownSpecies &&
                  !runHasDigitOrIon &&
                  !isChemEquation
                ) {
                  continue;
                }

                // Positive classification:
                // 1) Multi-letter element / chemical formula run (Fe, Cl, NaOH, H2O, FeCl3)
                // 2) Single element with numeric subscript or ion charge (O_2, H_2, Fe^{3+}, H^+)
                // 3) Element symbol inside chemical reaction equation (not isolated IUPAC variable)
                const isFormulaToken =
                  (hasAdjacentLetters &&
                    (matchesTwoLetterEl ||
                      matchesKnownSpecies ||
                      runHasDigitOrIon ||
                      isChemEquation)) ||
                  (chemRe.test(sym) && hasNumericOrIonSub) ||
                  (chemRe.test(sym) &&
                    isChemEquation &&
                    !(
                      runLetters.length === 1 &&
                      iupacIsolatedSet.has(sym) &&
                      !hasNumericOrIonSub
                    )) ||
                  // Also catch standalone 1-letter `chemRe` adjacent to '+' with another species if next/prev isn't '=' or math
                  (chemRe.test(sym) &&
                    !iupacIsolatedSet.has(sym) &&
                    Boolean(nextEl || prevEl) &&
                    isChemEquation);

                if (isFormulaToken) {
                  counts.chemKatexItalicElements += 1;
                  if (hits.chemKatexItalicElements.length < 10) {
                    hits.chemKatexItalicElements.push(runFull || sym);
                  }
                }
              }
            }
          }

          return { counts, hits };
        },
        {
          checkChem: isChemistry,
          chemRegexSource: CHEM_ELEMENT_RE.source,
          twoLetterList: Array.from(CHEM_TWO_LETTER_ELEMENTS),
          multiSpeciesList: CHEM_MULTI_LETTER_SPECIES_PREFIXES,
          iupacIsolatedList: Array.from(IUPAC_ISOLATED_VARS),
          iupacDeltaList: Array.from(IUPAC_DELTA_VARS),
          iupacKSubList: Array.from(IUPAC_K_SUBSCRIPTS),
        },
      );

      (Object.keys(totals) as Array<keyof G0RatchetMetrics>).forEach((key) => {
        totals[key] += res.counts[key];
        for (const s of res.hits[key]) {
          if (samples[key].length < 20) samples[key].push(s);
        }
      });
    } catch (err) {
      if (!isBenignFrameAccessError(err)) {
        if (frame === page.mainFrame()) throw err;
      }
    }
  }

  return { metrics: totals, samples };
}

/**
 * Ratchet Assertion: When a baseline object is provided, assert `actual <= baseline`.
 * During Wave A baseline capture (baseline omitted), does not fail.
 */
export function assertRatchetWithinBaseline(
  actual: G0RatchetMetrics,
  baseline?: Partial<G0RatchetMetrics> | null,
  contextLabel = "ratchet",
): void {
  if (!baseline) return;
  const failures: string[] = [];
  (Object.keys(actual) as Array<keyof G0RatchetMetrics>).forEach((key) => {
    const cap = baseline[key];
    if (typeof cap === "number" && actual[key] > cap) {
      failures.push(`${key}: ${actual[key]} > baseline ${cap}`);
    }
  });
  expect(
    failures,
    `${contextLabel}: visual ratchet regression above baseline`,
  ).toEqual([]);
}

/**
 * Phase 2 Hard-Fail Gate: All 5 visual ratchet metrics must strictly equal 0.
 */
export function assertRatchetZeroViolations(
  actual: G0RatchetMetrics,
  contextLabel = "ratchet",
): void {
  assertRatchetWithinBaseline(
    actual,
    G0_RATCHET_REFERENCE_BASELINES,
    contextLabel,
  );
}

/**
 * G1 Hard Gate 1: Lab tangent dot `<circle class="dt-lab-handle-dot">` must be visible
 * (`opacity > 0`, `r > 0`), its center `(cx, cy)` must lie strictly inside
 * `[data-mathlab-plot-clip] rect` mapped to client coordinates, and the legend strip
 * must not overlap the plot `<svg>`.
 */
export async function assertLabTangentAndLegend(
  page: Page,
  contextLabel = "lab",
  options: { requireHandle?: boolean } = {},
): Promise<void> {
  const requireHandle = options.requireHandle ?? false;
  const result = await page.evaluate(() => {
    const failures: string[] = [];
    const clipEl = document.querySelector<SVGClipPathElement>(
      "[data-mathlab-plot-clip]",
    );
    const clipRectEl = clipEl?.querySelector<SVGRectElement>("rect") ?? null;
    const plotSvg =
      (clipEl?.closest("svg") as SVGSVGElement | null) ??
      document.querySelector<SVGSVGElement>(".dt-lab-plot-box svg");

    if (!plotSvg || !clipRectEl) {
      return {
        foundPlot: false,
        dotCount: 0,
        failures: ["Missing Lab plot <svg> or [data-mathlab-plot-clip] rect"],
      };
    }

    const svgRect = plotSvg.getBoundingClientRect();
    if (svgRect.width <= 0 || svgRect.height <= 0) {
      return {
        foundPlot: false,
        dotCount: 0,
        failures: ["Lab plot <svg> has zero bounding box"],
      };
    }

    // Map clip rect SVG coordinates to client coordinates via getScreenCTM() or viewBox ratio
    const rx = Number.parseFloat(clipRectEl.getAttribute("x") || "0");
    const ry = Number.parseFloat(clipRectEl.getAttribute("y") || "0");
    const rw = Number.parseFloat(clipRectEl.getAttribute("width") || "0");
    const rh = Number.parseFloat(clipRectEl.getAttribute("height") || "0");

    let clipLeft = svgRect.left;
    let clipTop = svgRect.top;
    let clipRight = svgRect.right;
    let clipBottom = svgRect.bottom;

    const ctm = plotSvg.getScreenCTM();
    if (ctm) {
      const p1 = new DOMPoint(rx, ry).matrixTransform(ctm);
      const p2 = new DOMPoint(rx + rw, ry + rh).matrixTransform(ctm);
      clipLeft = Math.min(p1.x, p2.x);
      clipRight = Math.max(p1.x, p2.x);
      clipTop = Math.min(p1.y, p2.y);
      clipBottom = Math.max(p1.y, p2.y);
    } else if (plotSvg.viewBox?.baseVal && plotSvg.viewBox.baseVal.width > 0) {
      const vb = plotSvg.viewBox.baseVal;
      const sx = svgRect.width / vb.width;
      const sy = svgRect.height / vb.height;
      clipLeft = svgRect.left + (rx - vb.x) * sx;
      clipRight = svgRect.left + (rx + rw - vb.x) * sx;
      clipTop = svgRect.top + (ry - vb.y) * sy;
      clipBottom = svgRect.top + (ry + rh - vb.y) * sy;
    }

    const dots = [
      ...plotSvg.querySelectorAll<SVGCircleElement>("circle.dt-lab-handle-dot"),
    ];
    for (let i = 0; i < dots.length; i += 1) {
      const dot = dots[i];
      const cs = getComputedStyle(dot);
      const opacity = Number.parseFloat(cs.opacity || "1");
      const rAttr = Number.parseFloat(dot.getAttribute("r") || "0");
      const rect = dot.getBoundingClientRect();
      if (cs.display === "none" || cs.visibility === "hidden" || opacity <= 0) {
        failures.push(`handle-dot[${i}] is hidden (opacity=${opacity})`);
        continue;
      }
      if (rAttr <= 0 || rect.width <= 0 || rect.height <= 0) {
        failures.push(`handle-dot[${i}] has non-positive radius/box (r=${rAttr})`);
        continue;
      }
      const cx = rect.left + rect.width / 2;
      const cy = rect.top + rect.height / 2;
      if (
        cx < clipLeft - 0.5 ||
        cx > clipRight + 0.5 ||
        cy < clipTop - 0.5 ||
        cy > clipBottom + 0.5
      ) {
        failures.push(
          `handle-dot[${i}] center (${cx.toFixed(1)}, ${cy.toFixed(1)}) outside clip [${clipLeft.toFixed(1)}..${clipRight.toFixed(1)}, ${clipTop.toFixed(1)}..${clipBottom.toFixed(1)}]`,
        );
      }
    }

    // Verify external legend strip does not overlap plot <svg>
    const stage = plotSvg.closest(".dt-lab-stage");
    const plotBox = plotSvg.closest(".dt-lab-plot-box");
    const legendStrip = plotBox?.nextElementSibling as HTMLElement | null;
    if (stage && legendStrip) {
      const lRect = legendStrip.getBoundingClientRect();
      if (lRect.width > 0 && lRect.height > 0) {
        const ow = Math.min(svgRect.right, lRect.right) - Math.max(svgRect.left, lRect.left);
        const oh = Math.min(svgRect.bottom, lRect.bottom) - Math.max(svgRect.top, lRect.top);
        if (ow > 1 && oh > 1) {
          failures.push(
            `Lab legend overlaps plot <svg> by ${ow.toFixed(1)}x${oh.toFixed(1)}px`,
          );
        }
      }
    }

    return { foundPlot: true, dotCount: dots.length, failures };
  });

  expect(result.foundPlot, `${contextLabel}: Lab plot not found`).toBe(true);
  if (requireHandle) {
    expect(
      result.dotCount,
      `${contextLabel}: expected visible .dt-lab-handle-dot tangent handle`,
    ).toBeGreaterThan(0);
  }
  expect(
    result.failures,
    `${contextLabel}: Lab tangent dot / legend clearance violation`,
  ).toEqual([]);
}

/**
 * G1 Hard Gate 2: Across all frames in Dark mode, zero visible `<svg>` elements
 * (and their shape children outside defs/marker/symbol) may have computed pure-black
 * stroke (`rgb(0, 0, 0)` / `#000` / `#000000` / `black`) when `stroke !== "none"` and
 * `strokeWidth > 0`.
 */
export async function assertDarkSvgZeroPureBlackStroke(
  page: Page,
  contextLabel = "dark-svg",
): Promise<void> {
  const frames = Array.from(new Set([page.mainFrame(), ...page.frames()]));
  const violations: string[] = [];

  for (let frameIdx = 0; frameIdx < frames.length; frameIdx += 1) {
    const frame = frames[frameIdx];
    if (frame.isDetached()) continue;
    const frameTag = frame === page.mainFrame()
      ? "main"
      : `frame[${frameIdx}:${frame.url() || "about:srcdoc"}]`;

    try {
      const hits = await frame.evaluate(() => {
        const bad: string[] = [];
        const svgs = [...document.querySelectorAll<SVGSVGElement>("svg")].filter(
          (svg) => {
            if (svg.hasAttribute("data-lucern-defs")) return false;
            if (svg.closest("defs, marker, symbol, clipPath, mask, pattern")) {
              return false;
            }
            const cs = getComputedStyle(svg);
            if (cs.display === "none" || cs.visibility === "hidden") return false;
            const r = svg.getBoundingClientRect();
            return r.width > 0 && r.height > 0;
          },
        );

        const isPureBlack = (raw: string): boolean => {
          const s = raw.trim().toLowerCase();
          return (
            s === "rgb(0, 0, 0)" ||
            s === "rgba(0, 0, 0, 1)" ||
            s === "#000" ||
            s === "#000000" ||
            s === "black"
          );
        };

        for (const svg of svgs) {
          const shapes = [
            svg,
            ...svg.querySelectorAll<SVGElement>(
              "line, path, polygon, rect, circle, polyline, ellipse",
            ),
          ];
          for (const el of shapes) {
            if (
              el !== svg &&
              el.closest("defs, marker, symbol, clipPath, mask, pattern")
            ) {
              continue;
            }
            const cs = getComputedStyle(el);
            if (
              cs.display === "none" ||
              cs.visibility === "hidden" ||
              Number.parseFloat(cs.opacity || "1") <= 0.01
            ) {
              continue;
            }
            const stroke = (cs.stroke || "").trim();
            const strokeWidth = Number.parseFloat(cs.strokeWidth || "0");
            const strokeOpacity = Number.parseFloat(cs.strokeOpacity || "1");
            if (
              stroke &&
              stroke !== "none" &&
              stroke !== "transparent" &&
              strokeWidth > 0 &&
              strokeOpacity > 0.01 &&
              isPureBlack(stroke)
            ) {
              const id = el.id || el.getAttribute("class") || el.tagName.toLowerCase();
              bad.push(`${el.tagName.toLowerCase()}(${id}): stroke=${stroke}`);
            }
          }
        }
        return bad;
      });
      for (const hit of hits) {
        violations.push(`[${frameTag}] ${hit}`);
      }
    } catch (err) {
      if (!isBenignFrameAccessError(err)) {
        if (frame === page.mainFrame()) throw err;
      }
    }
  }

  expect(
    violations,
    `${contextLabel}: pure-black SVG strokes detected in Dark mode`,
  ).toEqual([]);
}

/**
 * G1 Hard Gate 3: On `hmath_conic_ecc_v1` with `e = 1` (parabola) and `e = 1.4`
 * (hyperbola), both symmetric halves / branches render inside the viewport with
 * non-zero bounding boxes.
 */
export async function assertConicBothBranches(
  page: Page,
  contextLabel = "conic",
): Promise<void> {
  const frames = Array.from(new Set([page.mainFrame(), ...page.frames()]));
  let targetFrame: Frame | null = null;

  for (const frame of frames) {
    if (frame.isDetached()) continue;
    try {
      const hasConic = await frame.evaluate(
        () => Boolean(document.querySelector("#ce-e") && document.querySelector("#ce-curve1")),
      );
      if (hasConic) {
        targetFrame = frame;
        break;
      }
    } catch (err) {
      if (!isBenignFrameAccessError(err)) throw err;
    }
  }

  expect(targetFrame, `${contextLabel}: hmath_conic_ecc_v1 frame not found`).not.toBeNull();
  const frame = targetFrame!;

  const setEccentricity = async (sliderVal: string) => {
    await frame.evaluate((val) => {
      const input = document.querySelector<HTMLInputElement>("#ce-e");
      if (!input) throw new Error("#ce-e slider missing");
      input.value = val;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.dispatchEvent(new Event("change", { bubbles: true }));
    }, sliderVal);
    await page.waitForTimeout(100);
  };

  // e = 1.0 (parabola): both upper and lower symmetric halves rendered inside SVG/viewport
  await setEccentricity("100");
  const parabolaCheck = await frame.evaluate(() => {
    const c1 = document.querySelector<SVGGeometryElement>("#ce-curve1");
    const svg = c1?.closest("svg");
    if (!c1 || !svg) return { ok: false, reason: "Missing #ce-curve1 or svg" };
    const geomStr = c1.getAttribute("points") || c1.getAttribute("d") || "";
    const r = c1.getBoundingClientRect();
    const sr = svg.getBoundingClientRect();
    if (r.width <= 10 || r.height <= 30) {
      return { ok: false, reason: `Parabola bounding box too small: ${r.width}x${r.height}` };
    }
    const midY = sr.top + sr.height / 2;
    if (!(r.top < midY - 10 && r.bottom > midY + 10)) {
      return {
        ok: false,
        reason: `Parabola missing symmetric half across axis (top=${r.top.toFixed(1)}, bottom=${r.bottom.toFixed(1)}, midY=${midY.toFixed(1)})`,
      };
    }
    const nums = geomStr.match(/-?\d+(?:\.\d+)?/g)?.map(Number) ?? [];
    const ys = nums.filter((_, idx) => idx % 2 === 1);
    const hasTop = ys.some((y) => y < 180);
    const hasBottom = ys.some((y) => y > 220);
    if (!hasTop || !hasBottom) {
      return { ok: false, reason: `Parabola path missing upper/lower coordinates (hasTop=${hasTop}, hasBottom=${hasBottom})` };
    }
    if (r.right < 0 || r.left > window.innerWidth || r.bottom < 0 || r.top > window.innerHeight) {
      return { ok: false, reason: "Parabola outside viewport" };
    }
    return { ok: true, reason: "" };
  });
  expect(parabolaCheck.ok, `${contextLabel} (e=1): ${parabolaCheck.reason}`).toBe(true);

  // e = 1.4 (hyperbola): both left and right branches (#ce-curve1 & #ce-curve2) rendered
  await setEccentricity("140");
  const hyperbolaCheck = await frame.evaluate(() => {
    const c1 = document.querySelector<SVGGeometryElement>("#ce-curve1");
    const c2 = document.querySelector<SVGGeometryElement>("#ce-curve2");
    if (!c1 || !c2) return { ok: false, reason: "Missing #ce-curve1 or #ce-curve2" };
    const r1 = c1.getBoundingClientRect();
    const r2 = c2.getBoundingClientRect();
    if (r1.width <= 4 || r1.height <= 20) {
      return { ok: false, reason: `Hyperbola branch 1 too small: ${r1.width}x${r1.height}` };
    }
    if (r2.width <= 4 || r2.height <= 20) {
      return { ok: false, reason: `Hyperbola branch 2 too small: ${r2.width}x${r2.height}` };
    }
    if (
      r1.right < 0 || r1.left > window.innerWidth ||
      r2.right < 0 || r2.left > window.innerWidth
    ) {
      return { ok: false, reason: "Hyperbola branches outside viewport" };
    }
    return { ok: true, reason: "" };
  });
  expect(hyperbolaCheck.ok, `${contextLabel} (e=1.4): ${hyperbolaCheck.reason}`).toBe(true);
}

/**
 * G1 Hard Gate 4: `ComposerPet` home clearance & reduced-motion freeze.
 * Verifies `[data-composer-pet-perch]` is visible, does not overlap `.dt-composer-surface`
 * interactive controls or sample-pack pills / `#learning-start-title` above it, passes
 * `assertHomeComposerWithinViewport`, and under `reducedMotion` has `transitionDuration === "0s"`
 * with zero interval DOM mutations over 400ms.
 */
export async function assertComposerPetClearance(
  page: Page,
  options: { contextLabel?: string; reducedMotion?: boolean } = {},
): Promise<void> {
  const contextLabel = options.contextLabel ?? "composer-pet";
  await assertHomeComposerWithinViewport(page, contextLabel);

  const check = await page.evaluate(() => {
    const perch = document.querySelector<HTMLElement>("[data-composer-pet-perch]");
    if (!perch) {
      return { found: false, failures: ["[data-composer-pet-perch] not found"] };
    }
    const cs = getComputedStyle(perch);
    const pr = perch.getBoundingClientRect();
    if (cs.display === "none" || cs.visibility === "hidden" || pr.width <= 0 || pr.height <= 0) {
      return { found: false, failures: ["[data-composer-pet-perch] is not visible"] };
    }

    const failures: string[] = [];
    const overlaps = (a: DOMRect, b: DOMRect): boolean => {
      const ow = Math.min(a.right, b.right) - Math.max(a.left, b.left);
      const oh = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      return ow > 0.5 && oh > 0.5;
    };

    const composer = document.querySelector<HTMLElement>(".dt-composer-surface");
    if (composer) {
      const cr = composer.getBoundingClientRect();
      if (pr.bottom > cr.top + 4) {
        failures.push(
          `perch bottom (${pr.bottom.toFixed(1)}) intrudes >4px below composer top (${cr.top.toFixed(1)})`,
        );
      }
      const controls = [
        ...composer.querySelectorAll<HTMLElement>(
          "textarea, input, button, a, select, [role='button']",
        ),
      ];
      for (const ctrl of controls) {
        const ccs = getComputedStyle(ctrl);
        if (ccs.display === "none" || ccs.visibility === "hidden") continue;
        const r = ctrl.getBoundingClientRect();
        if (r.width <= 0 || r.height <= 0) continue;
        if (overlaps(pr, r)) {
          failures.push(
            `perch overlaps composer control <${ctrl.tagName.toLowerCase()}>`,
          );
        }
      }
    }

    const aboveSelectors = [
      '[data-testid="quickstart-sample-pack-card"]',
      '[data-testid="quickstart-chat-sample-pills"]',
      '[data-testid="dismissed-model-setup-strip"]',
      "#learning-start-title",
    ];
    for (const sel of aboveSelectors) {
      for (const el of document.querySelectorAll<HTMLElement>(sel)) {
        const acs = getComputedStyle(el);
        if (acs.display === "none" || acs.visibility === "hidden") continue;
        const ar = el.getBoundingClientRect();
        if (ar.width <= 0 || ar.height <= 0) continue;
        if (overlaps(pr, ar)) {
          failures.push(
            `perch top (${pr.top.toFixed(1)}) overlaps above element ${sel} bottom (${ar.bottom.toFixed(1)})`,
          );
        }
      }
    }

    return {
      found: true,
      transitionDuration: cs.transitionDuration,
      failures,
    };
  });

  expect(check.found, `${contextLabel}: ComposerPet perch missing or hidden`).toBe(true);
  expect(
    check.failures,
    `${contextLabel}: ComposerPet clearance violation`,
  ).toEqual([]);

  if (options.reducedMotion) {
    const durations = (check.transitionDuration || "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    expect(
      durations.every((d) => d === "0s" || d === "0ms"),
      `${contextLabel}: expected 0s transitionDuration under reducedMotion, got "${check.transitionDuration}"`,
    ).toBe(true);

    const mutationCount = await page.evaluate(
      () =>
        new Promise<number>((resolve) => {
          const perch = document.querySelector("[data-composer-pet-perch]");
          if (!perch) {
            resolve(-1);
            return;
          }
          let count = 0;
          const obs = new MutationObserver((list) => {
            count += list.length;
          });
          obs.observe(perch, {
            attributes: true,
            childList: true,
            subtree: true,
            characterData: true,
          });
          window.setTimeout(() => {
            obs.disconnect();
            resolve(count);
          }, 420);
        }),
    );
    expect(
      mutationCount,
      `${contextLabel}: expected 0 interval DOM mutations over 400ms under reducedMotion`,
    ).toBe(0);
  }
}
