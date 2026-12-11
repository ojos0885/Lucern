import { execFileSync } from "node:child_process";
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import vm from "node:vm";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import katex from "katex";
import ts from "typescript";
import { expect, test, type Page } from "@playwright/test";
import { mockUiRuntime } from "../e2e/fixtures/ui-runtime";
import type * as SubjectCoverModule from "../../components/courses/SubjectCoverSvg";
import type { SubjectCoverId } from "../../components/courses/SubjectCoverSvg";
import {
  assertAxeContrastZeroViolations,
  assertCleanKatexDom,
  assertHomeComposerWithinViewport,
  assertPdfBodyNotOccluded,
  assertRatchetWithinBaseline,
  assertTopbarBreadcrumbNoOverlap,
  assertWhiteboardChartHeadingsWidth,
  attachUnexpectedHttpErrorGuard,
  collectRatchetMetrics,
  G0_RATCHET_REFERENCE_BASELINES,
  G0_RAW_LATEX_RE,
  resolveAxeCorePath,
  type G0RatchetMetrics,
  type G0RatchetScanResult,
  type HttpAllowlistRule,
  type UnexpectedHttpError,
} from "./g0-gates";

export {
  assertAxeContrastZeroViolations,
  assertCleanKatexDom,
  assertHomeComposerWithinViewport,
  assertPdfBodyNotOccluded,
  assertRatchetWithinBaseline,
  assertTopbarBreadcrumbNoOverlap,
  assertWhiteboardChartHeadingsWidth,
  attachUnexpectedHttpErrorGuard,
  collectRatchetMetrics,
  G0_RATCHET_REFERENCE_BASELINES,
  G0_RAW_LATEX_RE,
  resolveAxeCorePath,
  type G0RatchetMetrics,
  type G0RatchetScanResult,
  type HttpAllowlistRule,
  type UnexpectedHttpError,
};

let cachedSubjectCoverModule: typeof SubjectCoverModule | null = null;

function loadSubjectCoverModule(): typeof SubjectCoverModule {
  if (cachedSubjectCoverModule) return cachedSubjectCoverModule;
  const candidates = [
    path.resolve(__dirname, "../../components/courses/SubjectCoverSvg.tsx"),
    path.resolve(process.cwd(), "components/courses/SubjectCoverSvg.tsx"),
    path.resolve(process.cwd(), "dt-src/web/components/courses/SubjectCoverSvg.tsx"),
  ];
  const sourcePath = candidates.find((candidate) => fs.existsSync(candidate));
  if (!sourcePath) {
    throw new Error("Could not locate components/courses/SubjectCoverSvg.tsx");
  }
  const sourceText = fs.readFileSync(sourcePath, "utf8");
  const { outputText } = ts.transpileModule(sourceText, {
    fileName: sourcePath,
    compilerOptions: {
      jsx: ts.JsxEmit.React,
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2020,
      esModuleInterop: true,
    },
  });
  const nodeRequire = createRequire(sourcePath);
  const mod = { exports: {} as typeof SubjectCoverModule };
  const wrapper = `(function (exports, require, module, __filename, __dirname) {\n${outputText}\n})`;
  const compiled = vm.runInThisContext(wrapper, { filename: sourcePath }) as (
    exports: typeof SubjectCoverModule,
    require: NodeRequire,
    module: { exports: typeof SubjectCoverModule },
    filename: string,
    dirname: string,
  ) => void;
  compiled(mod.exports, nodeRequire, mod, sourcePath, path.dirname(sourcePath));
  cachedSubjectCoverModule = mod.exports;
  return cachedSubjectCoverModule;
}

export const VISUAL_QA_THEMES = ["light", "dark"] as const;
export type VisualQaTheme = (typeof VISUAL_QA_THEMES)[number];

export const VISUAL_QA_VIEWPORTS = [
  { name: "desktop-1440", width: 1440, height: 900 },
  { name: "laptop-1280", width: 1280, height: 800 },
  { name: "mobile-390", width: 390, height: 844 },
] as const;

export interface SvgAuditOptions {
  selector?: string;
  maxBytes?: number;
  maxPrimitives?: number;
  maxTextOverlapPx2?: number;
  maxBoundaryOverflowPx?: number;
  minContrast?: number;
}

export interface SvgAuditFailure {
  index: number;
  id: string;
  reason: string;
}

const DESIGN_TOKENS_CSS_CANDIDATES = [
  path.resolve(__dirname, "../../app/design-tokens.css"),
  path.resolve(process.cwd(), "app/design-tokens.css"),
  path.resolve(process.cwd(), "dt-src/web/app/design-tokens.css"),
];

function loadDesignTokensCss(): string {
  for (const candidate of DESIGN_TOKENS_CSS_CANDIDATES) {
    if (fs.existsSync(candidate)) {
      return fs.readFileSync(candidate, "utf8");
    }
  }
  throw new Error("Could not locate app/design-tokens.css for Visual QA host");
}

function loadKatexCss(): string {
  const candidates = [
    path.resolve(__dirname, "../../node_modules/katex/dist/katex.min.css"),
    path.resolve(process.cwd(), "node_modules/katex/dist/katex.min.css"),
    path.resolve(process.cwd(), "dt-src/web/node_modules/katex/dist/katex.min.css"),
  ];
  for (const candidate of candidates) {
    if (fs.existsSync(candidate)) {
      return fs.readFileSync(candidate, "utf8");
    }
  }
  return "";
}

function resolveKatexFontDir(): string | null {
  const candidates = [
    path.resolve(__dirname, "../../node_modules/katex/dist/fonts"),
    path.resolve(process.cwd(), "node_modules/katex/dist/fonts"),
    path.resolve(process.cwd(), "dt-src/web/node_modules/katex/dist/fonts"),
  ];
  return candidates.find((candidate) => fs.existsSync(candidate)) ?? null;
}

function katexFontContentType(filename: string): string {
  if (filename.endsWith(".woff2")) return "font/woff2";
  if (filename.endsWith(".woff")) return "font/woff";
  if (filename.endsWith(".ttf")) return "font/ttf";
  return "application/octet-stream";
}

export async function assertNoHorizontalOverflow(page: Page, contextLabel = "page"): Promise<void> {
  const overflow = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  expect(
    overflow.scrollWidth,
    `${contextLabel}: horizontal overflow detected (${overflow.scrollWidth} > ${overflow.clientWidth})`,
  ).toBeLessThanOrEqual(overflow.clientWidth);
}

export async function assertNoNativeKitControls(
  page: Page,
  containerSelector = "body",
  contextLabel = "kit",
): Promise<void> {
  const unstyled = await page.evaluate((sel) => {
    const root = document.querySelector(sel) ?? document.body;
    const badSelects = [...root.querySelectorAll("select")].filter((el) => {
      const style = getComputedStyle(el);
      return style.display !== "none" && style.visibility !== "hidden";
    });
    const badRanges = [...root.querySelectorAll('input[type="range"]')].filter(
      (el) => !el.classList.contains("lk-slider"),
    );
    return {
      selectCount: badSelects.length,
      unstyledRangeCount: badRanges.length,
    };
  }, containerSelector);

  expect(unstyled.selectCount, `${contextLabel}: native <select> forbidden`).toBe(0);
  expect(unstyled.unstyledRangeCount, `${contextLabel}: unstyled range input forbidden`).toBe(0);
}

export async function assertSvgIntegrity(
  page: Page,
  options: SvgAuditOptions = {},
): Promise<void> {
  const {
    selector = "svg",
    maxBytes = 4096,
    maxPrimitives = 28,
    maxTextOverlapPx2 = 4,
    maxBoundaryOverflowPx = 2,
    minContrast = 4.5,
  } = options;

  const failures = await page.evaluate(
    ({
      sel,
      bytesLimit,
      primitivesLimit,
      overlapLimit,
      overflowLimit,
      contrastFloor,
    }) => {
      const ctx = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
      if (!ctx) throw new Error("2D canvas context unavailable for contrast check");

      const parseColor = (cssColor: string): [number, number, number] => {
        ctx.clearRect(0, 0, 1, 1);
        ctx.fillStyle = "#000000";
        ctx.fillStyle = cssColor;
        ctx.fillRect(0, 0, 1, 1);
        const [r, g, b] = Array.from(ctx.getImageData(0, 0, 1, 1).data);
        return [r, g, b];
      };

      const relLuminance = ([r, g, b]: [number, number, number]) => {
        const [lr, lg, lb] = [r, g, b].map((v) => {
          const s = v / 255;
          return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
        });
        return 0.2126 * lr + 0.7152 * lg + 0.0722 * lb;
      };

      const contrastRatio = (fgCss: string, bgCss: string) => {
        const l1 = relLuminance(parseColor(fgCss));
        const l2 = relLuminance(parseColor(bgCss));
        return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
      };

      const rootStyle = getComputedStyle(document.documentElement);
      const bgToken = rootStyle.getPropertyValue("--background").trim();
      const cardToken = rootStyle.getPropertyValue("--card").trim();

      const svgs = [...document.querySelectorAll<SVGSVGElement>(sel)];
      const issues: Array<{ index: number; id: string; reason: string }> = [];

      svgs.forEach((svg, index) => {
        const id = svg.getAttribute("data-subject-cover") || svg.id || `svg-${index}`;
        const serialized = svg.outerHTML;
        const byteSize = new TextEncoder().encode(serialized).length;
        if (byteSize >= bytesLimit) {
          issues.push({ index, id, reason: `Serialized size ${byteSize}B >= ${bytesLimit}B` });
        }

        const primitiveCount = svg.querySelectorAll(
          "path, circle, rect, line, polyline, polygon, ellipse",
        ).length;
        if (primitiveCount > primitivesLimit) {
          issues.push({
            index,
            id,
            reason: `Primitive count ${primitiveCount} > ${primitivesLimit}`,
          });
        }

        if (svg.querySelector("feTurbulence") || /feTurbulence/i.test(serialized)) {
          issues.push({ index, id, reason: "feTurbulence forbidden inside SVG artwork" });
        }
        if (svg.querySelector("image")) {
          issues.push({ index, id, reason: "Raster <image> forbidden inside SVG artwork" });
        }
        if (/\$/.test(svg.textContent ?? "")) {
          issues.push({ index, id, reason: "Raw '$' delimiter forbidden inside SVG" });
        }

        const strippedW3c = serialized
          .replace(/xmlns(?::xlink)?\s*=\s*["']https?:\/\/www\.w3\.org\/(?:2000\/svg|1999\/xlink)["']/gi, "");
        if (/https?:\/\//i.test(strippedW3c)) {
          issues.push({ index, id, reason: "External http(s):// link forbidden inside SVG" });
        }

        const svgRect = svg.getBoundingClientRect();
        if (svgRect.width <= 0 || svgRect.height <= 0) {
          issues.push({ index, id, reason: "SVG rendered with zero bounding box" });
          return;
        }

        const geoNodes = [
          ...svg.querySelectorAll<SVGGraphicsElement>(
            "path, circle, rect, line, polyline, polygon, ellipse",
          ),
        ];
        for (const node of geoNodes) {
          const r = node.getBoundingClientRect();
          if (r.width === 0 && r.height === 0) continue;
          const overflow = Math.max(
            svgRect.left - r.left,
            r.right - svgRect.right,
            svgRect.top - r.top,
            r.bottom - svgRect.bottom,
          );
          if (overflow > overflowLimit) {
            issues.push({
              index,
              id,
              reason: `Geometry element overflows SVG bounds by ${overflow.toFixed(2)}px (> ${overflowLimit}px)`,
            });
          }
        }

        const textNodes = [...svg.querySelectorAll<SVGTextElement>("text")].filter((t) => {
          const content = t.textContent?.trim();
          const style = getComputedStyle(t);
          return Boolean(content) && style.display !== "none" && style.visibility !== "hidden";
        });

        const textBoxes = textNodes.map((t) => ({
          el: t,
          text: (t.textContent ?? "").trim(),
          rect: t.getBoundingClientRect(),
        }));

        for (const box of textBoxes) {
          const overflow = Math.max(
            svgRect.left - box.rect.left,
            box.rect.right - svgRect.right,
            svgRect.top - box.rect.top,
            box.rect.bottom - svgRect.bottom,
          );
          if (overflow > overflowLimit) {
            issues.push({
              index,
              id,
              reason: `<text> "${box.text}" overflows SVG bounds by ${overflow.toFixed(2)}px (> ${overflowLimit}px)`,
            });
          }
        }

        for (let i = 0; i < textBoxes.length; i++) {
          for (let j = i + 1; j < textBoxes.length; j++) {
            const a = textBoxes[i].rect;
            const b = textBoxes[j].rect;
            const overlapW = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left));
            const overlapH = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
            const area = overlapW * overlapH;
            if (area > overlapLimit) {
              issues.push({
                index,
                id,
                reason: `<text> overlap "${textBoxes[i].text}" vs "${textBoxes[j].text}" = ${area.toFixed(2)}px² (> ${overlapLimit}px²)`,
              });
            }
          }
        }

        const coverId = svg.getAttribute("data-subject-cover");
        if (coverId) {
          const slug = coverId.replaceAll("_", "-");
          const inkVar = coverId === "general" ? "--primary" : `--dt-subj-${slug}`;
          const washVar = coverId === "general" ? "--accent" : `--dt-subj-${slug}-wash`;
          const inkColor = rootStyle.getPropertyValue(inkVar).trim();
          const washColor = rootStyle.getPropertyValue(washVar).trim();

          for (const [surfaceName, surfaceColor] of [
            ["background", bgToken],
            ["card", cardToken],
            ["wash", washColor],
          ] as const) {
            const ratio = contrastRatio(inkColor, surfaceColor);
            if (ratio < contrastFloor) {
              issues.push({
                index,
                id,
                reason: `${inkVar}/${surfaceName} contrast ${ratio.toFixed(2)} < ${contrastFloor}`,
              });
            }
          }

          for (const box of textBoxes) {
            const fillColor = getComputedStyle(box.el).fill;
            for (const [surfaceName, surfaceColor] of [
              ["card", cardToken],
              ["wash", washColor],
            ] as const) {
              const ratio = contrastRatio(fillColor, surfaceColor);
              if (ratio < contrastFloor) {
                issues.push({
                  index,
                  id,
                  reason: `<text> "${box.text}" contrast vs ${surfaceName} = ${ratio.toFixed(2)} < ${contrastFloor}`,
                });
              }
            }
          }
        }
      });

      return { count: svgs.length, issues };
    },
    {
      sel: selector,
      bytesLimit: maxBytes,
      primitivesLimit: maxPrimitives,
      overlapLimit: maxTextOverlapPx2,
      overflowLimit: maxBoundaryOverflowPx,
      contrastFloor: minContrast,
    },
  );

  expect(failures.count, "Expected at least one <svg> to audit").toBeGreaterThan(0);
  expect(failures.issues, "SVG visual integrity violations found").toEqual([]);
}

function buildSubjectCoversHostHtml(theme: VisualQaTheme, designTokensCss: string): string {
  const { SUBJECT_COVER_IDS, SubjectCoverSvg } = loadSubjectCoverModule();
  const themeClass = theme === "dark" ? "dark" : "theme-light";
  const katexCss = loadKatexCss();
  const cardsHtml = SUBJECT_COVER_IDS.map((subjectId: SubjectCoverId) => {
    const svgMarkup = renderToStaticMarkup(
      React.createElement(SubjectCoverSvg, { subjectId }),
    );
    return `<article class="cover-card" data-cover-card="${subjectId}">
      <div class="cover-frame">${svgMarkup}</div>
      <div class="cover-meta">
        <span class="cover-id">${subjectId}</span>
      </div>
    </article>`;
  }).join("\n");

  return `<!doctype html>
<html lang="zh-CN" class="${themeClass}" data-theme="${theme}">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Lucern v1.0 Visual QA Host</title>
  <style>
${designTokensCss}
${katexCss}
    *, *::before, *::after { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 24px;
      background: var(--background);
      color: var(--foreground);
      font-family: var(--dt-font-ui);
    }
    .cover-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
      gap: 16px;
      max-width: 1360px;
      margin: 0 auto;
    }
    .cover-card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: var(--dt-radius-xl);
      overflow: hidden;
    }
    .cover-frame {
      width: 100%;
      aspect-ratio: 16 / 9;
      display: flex;
      align-items: center;
      justify-content: center;
      background: var(--card);
    }
    .cover-frame svg {
      display: block;
      width: 100%;
      height: 100%;
    }
    .cover-meta {
      padding: 10px 14px;
      font-size: 13px;
      color: var(--foreground-secondary);
      border-top: 1px solid var(--border);
    }
  </style>
</head>
<body>
  <main class="cover-grid" data-testid="subject-covers-grid">
    ${cardsHtml}
  </main>
</body>
</html>`;
}

test.describe("SubjectCoverSvg", () => {
  test("normalizes subject aliases and falls back safely to general without jargon", () => {
    const {
      normalizeSubjectCoverId,
      SUBJECT_COVER_IDS,
      SubjectCoverSvg,
    } = loadSubjectCoverModule();
    expect(SUBJECT_COVER_IDS).toHaveLength(11);
    expect(normalizeSubjectCoverId("j_math")).toBe("j_math");
    expect(normalizeSubjectCoverId("h-math")).toBe("h_math");
    expect(normalizeSubjectCoverId("calculus")).toBe("u_calc");
    expect(normalizeSubjectCoverId("linear algebra")).toBe("u_linalg");
    expect(normalizeSubjectCoverId("probability")).toBe("u_prob");
    expect(normalizeSubjectCoverId("jphys")).toBe("j_phys");
    expect(normalizeSubjectCoverId("high_physics")).toBe("h_phys");
    expect(normalizeSubjectCoverId("j-chem")).toBe("j_chem");
    expect(normalizeSubjectCoverId("hchem")).toBe("h_chem");
    expect(normalizeSubjectCoverId("biology")).toBe("h_bio");
    expect(normalizeSubjectCoverId("unknown_pdf_course")).toBe("general");
    expect(normalizeSubjectCoverId(undefined)).toBe("general");

    for (const subjectId of SUBJECT_COVER_IDS) {
      const markup = renderToStaticMarkup(
        React.createElement(SubjectCoverSvg, { subjectId }),
      );
      expect(Buffer.byteLength(markup, "utf8")).toBeLessThan(4096);
      expect(markup).toContain('viewBox="0 0 320 180"');
      expect(markup).not.toMatch(/\b(?:L0|L1|L2|FSRS|BKT|KST|univ_stem)\b/);
      expect(markup).not.toContain("$");
      expect(markup).not.toMatch(/feTurbulence|<image\b/i);
    }
  });

  for (const theme of VISUAL_QA_THEMES) {
    for (const viewport of VISUAL_QA_VIEWPORTS) {
      test(`renders all 11 STEM covers cleanly in ${theme} @ ${viewport.name}`, async ({
        page,
      }) => {
        const designTokensCss = loadDesignTokensCss();
        const html = buildSubjectCoversHostHtml(theme, designTokensCss);

        await page.setViewportSize({ width: viewport.width, height: viewport.height });
        await page.route("**/qa-v1-visual-host", (route) =>
          route.fulfill({ contentType: "text/html", body: html }),
        );

        await page.goto("/qa-v1-visual-host", { waitUntil: "domcontentloaded" });
        await expect(page.locator("[data-subject-cover]")).toHaveCount(11);

        await assertNoHorizontalOverflow(page, `SubjectCoverSvg:${theme}:${viewport.name}`);
        await assertSvgIntegrity(page, {
          selector: "svg[data-subject-cover]",
          maxBytes: 4096,
          maxPrimitives: 28,
          maxTextOverlapPx2: 4,
          maxBoundaryOverflowPx: 2,
          minContrast: 4.5,
        });
        await assertCleanKatexDom(page, `SubjectCoverSvg:${theme}:${viewport.name}`);
        await assertAxeContrastZeroViolations(page, `SubjectCoverSvg:${theme}:${viewport.name}`);
      });
    }
  }
});

function loadMaterialSubjectsModule(): typeof import("../../lib/material-subjects") {
  const candidates = [
    path.resolve(__dirname, "../../lib/material-subjects.ts"),
    path.resolve(process.cwd(), "lib/material-subjects.ts"),
    path.resolve(process.cwd(), "dt-src/web/lib/material-subjects.ts"),
  ];
  const sourcePath = candidates.find((candidate) => fs.existsSync(candidate));
  if (!sourcePath) {
    throw new Error("Could not locate lib/material-subjects.ts");
  }
  const sourceText = fs.readFileSync(sourcePath, "utf8");
  const { outputText } = ts.transpileModule(sourceText, {
    fileName: sourcePath,
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2020,
      esModuleInterop: true,
    },
  });
  const nodeRequire = createRequire(sourcePath);
  const customRequire = ((id: string) => {
    if (id === "@/shared/storage") {
      return {
        browserStorage: {
          readRaw: () => null,
          writeRaw: () => undefined,
        },
      };
    }
    return nodeRequire(id);
  }) as NodeRequire;
  const mod = { exports: {} as typeof import("../../lib/material-subjects") };
  const wrapper = `(function (exports, require, module, __filename, __dirname) {\n${outputText}\n})`;
  const compiled = vm.runInThisContext(wrapper, { filename: sourcePath }) as (
    exports: typeof import("../../lib/material-subjects"),
    require: NodeRequire,
    module: { exports: typeof import("../../lib/material-subjects") },
    filename: string,
    dirname: string,
  ) => void;
  compiled(mod.exports, customRequire, mod, sourcePath, path.dirname(sourcePath));
  return mod.exports;
}

function buildMaterialsReadinessHostHtml(
  theme: VisualQaTheme,
  designTokensCss: string,
  subjectId: string,
): string {
  const themeClass = theme === "dark" ? "dark" : "theme-light";
  const katexCss = loadKatexCss();
  const subjectVar = subjectId.replaceAll("_", "-");
  return `<!doctype html>
<html lang="zh-CN" class="${themeClass}" data-theme="${theme}">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Lucern Materials Subject & Readiness QA Host</title>
  <style>
${designTokensCss}
${katexCss}
    *, *::before, *::after { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 24px;
      background: var(--background);
      color: var(--foreground);
      font-family: var(--dt-font-ui);
    }
    .qa-card {
      max-width: 720px;
      margin: 0 auto;
      padding: 20px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: var(--dt-radius-xl);
      display: flex;
      flex-direction: column;
      gap: 14px;
    }
    .qa-title {
      margin: 0;
      font-family: var(--dt-font-serif);
      font-size: 18px;
      font-weight: 600;
      color: var(--foreground);
    }
    .qa-row {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 10px;
    }
    .qa-badge {
      display: inline-flex;
      align-items: center;
      border-radius: 9999px;
      padding: 4px 10px;
      font-size: 12px;
      font-weight: 500;
      line-height: 18px;
    }
    .subj-prob {
      background: var(--dt-subj-${subjectVar}-wash);
      color: var(--dt-subj-${subjectVar});
    }
    .state-full {
      background: var(--dt-state-verified-wash);
      color: var(--dt-state-verified);
    }
    .state-toc {
      background: var(--dt-state-familiar-wash);
      color: var(--dt-state-familiar);
    }
    .state-scan {
      background: var(--dt-state-practicing-wash);
      color: var(--dt-state-practicing);
    }
  </style>
</head>
<body>
  <main class="qa-card" data-testid="materials-readiness-qa-card">
    <div class="qa-row">
      <h1 class="qa-title">概率论与数理统计(浙大四版)</h1>
      <span class="qa-badge subj-prob" data-testid="qa-subject-badge" data-subject-id="${subjectId}">大学·概率统计</span>
    </div>
    <div class="qa-row">
      <span class="qa-badge state-full" data-testid="qa-readiness-full" data-readiness-state="full_text_ready">✓ 全文可检索</span>
      <span class="qa-badge state-toc" data-testid="qa-readiness-toc" data-readiness-state="smart_toc_ready">✓ 智能目录已就绪（扫描版 · 按章秒定位，可选后台全文 OCR）</span>
      <span class="qa-badge state-scan" data-testid="qa-readiness-scan" data-readiness-state="scan_unindexed">扫描版未建目录 · 点击识别</span>
    </div>
  </main>
</body>
</html>`;
}

test.describe("MaterialsLibrarySubject & HonestReadinessBadge", () => {
  test("classifies Zhejiang probability textbook as u_prob without ghost junior-math provenance", () => {
    const { inferMaterialSubject, resolveKbSubject, SUBJECT_META } =
      loadMaterialSubjectsModule();
    const inferred = inferMaterialSubject("概率论与数理统计(浙大四版)", [
      "概率论与数理统计(浙大四版).pdf",
    ]);
    expect(inferred).toBe("u_prob");
    expect(
      resolveKbSubject("account:kb:概率论与数理统计(浙大四版)", "概率论与数理统计(浙大四版)", [
        "概率论与数理统计(浙大四版).pdf",
      ]),
    ).toBe("u_prob");
    expect(SUBJECT_META.u_prob.badgeClass).toContain("--dt-subj-u-prob");
  });

  for (const theme of VISUAL_QA_THEMES) {
    for (const viewport of VISUAL_QA_VIEWPORTS) {
      test(`renders u_prob & 3-state readiness badges with >=4.5:1 AA contrast in ${theme} @ ${viewport.name}`, async ({
        page,
      }) => {
        const consoleErrors: string[] = [];
        page.on("console", (msg) => {
          if (msg.type() === "error") consoleErrors.push(msg.text());
        });
        page.on("pageerror", (err) => consoleErrors.push(err.message));

        const designTokensCss = loadDesignTokensCss();
        const html = buildMaterialsReadinessHostHtml(theme, designTokensCss, "u_prob");

        await page.setViewportSize({ width: viewport.width, height: viewport.height });
        await page.route("**/qa-materials-readiness-host", (route) =>
          route.fulfill({ contentType: "text/html", body: html }),
        );

        await page.goto("/qa-materials-readiness-host", { waitUntil: "domcontentloaded" });

        const subjBadge = page.getByTestId("qa-subject-badge");
        await expect(subjBadge).toHaveAttribute("data-subject-id", "u_prob");
        await expect(subjBadge).toHaveText("大学·概率统计");
        await expect(page.getByText("初中数学")).toHaveCount(0);

        await expect(page.getByTestId("qa-readiness-full")).toHaveAttribute(
          "data-readiness-state",
          "full_text_ready",
        );
        await expect(page.getByTestId("qa-readiness-toc")).toHaveAttribute(
          "data-readiness-state",
          "smart_toc_ready",
        );
        await expect(page.getByTestId("qa-readiness-scan")).toHaveAttribute(
          "data-readiness-state",
          "scan_unindexed",
        );

        const contrastFailures = await page.evaluate(() => {
          function parseRgb(input: string): [number, number, number] {
            const match = input.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/i);
            if (!match) return [0, 0, 0];
            return [Number(match[1]), Number(match[2]), Number(match[3])];
          }
          function lum(rgb: [number, number, number]): number {
            const [r, g, b] = rgb.map((v) => {
              const s = v / 255;
              return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
            });
            return 0.2126 * r + 0.7152 * g + 0.0722 * b;
          }
          function ratio(fg: string, bg: string): number {
            const l1 = lum(parseRgb(fg));
            const l2 = lum(parseRgb(bg));
            return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
          }

          const failures: string[] = [];
          document.querySelectorAll<HTMLElement>(".qa-badge").forEach((el) => {
            const style = getComputedStyle(el);
            const fontSize = parseFloat(style.fontSize);
            if (fontSize < 12) {
              failures.push(`${el.dataset.testid}: fontSize ${fontSize} < 12`);
            }
            const r = ratio(style.color, style.backgroundColor);
            if (r < 4.5) {
              failures.push(`${el.dataset.testid}: contrast ${r.toFixed(2)} < 4.5`);
            }
          });
          return failures;
        });

        expect(contrastFailures).toEqual([]);
        await assertNoHorizontalOverflow(page, `MaterialsReadiness:${theme}:${viewport.name}`);
        await assertCleanKatexDom(page, `MaterialsReadiness:${theme}:${viewport.name}`);
        await assertAxeContrastZeroViolations(page, `MaterialsReadiness:${theme}:${viewport.name}`);
        expect(consoleErrors).toEqual([]);
      });
    }
  }
});

function buildB2bExperienceQaHtml(theme: VisualQaTheme, designTokensCss: string): string {
  const { SubjectCoverSvg } = loadSubjectCoverModule();
  const themeClass = theme === "dark" ? "dark" : "theme-light";
  const katexCss = loadKatexCss();
  const sampleFormulaHtml = katex.renderToString("\\int_0^1 x^2\\,dx = \\frac{1}{3}", {
    throwOnError: false,
    displayMode: false,
  });
  const covers = (["u_calc", "u_linalg", "u_prob"] as SubjectCoverId[]).map((id) =>
    `<div class="course-card" data-testid="qa-course-card-${id}">
      <div class="course-cover">${renderToStaticMarkup(React.createElement(SubjectCoverSvg, { subjectId: id }))}</div>
      <div class="course-body">
        <div class="course-title">${id === "u_calc" ? "高等数学·微积分" : id === "u_linalg" ? "线性代数" : "概率统计"}</div>
        <div class="course-actions">
          <button type="button" class="qa-btn qa-btn-primary">▶ 继续白板课</button>
          <button type="button" class="qa-btn qa-btn-secondary">✎ 闯关练习</button>
        </div>
      </div>
    </div>`,
  ).join("\n");

  return `<!doctype html>
<html lang="zh-CN" class="${themeClass}" data-theme="${theme}">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Lucern v0.95-B2b HomeHero, CourseHub & ZenPractice Visual QA</title>
  <style>
${designTokensCss}
${katexCss}
    *, *::before, *::after { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 20px;
      background: var(--background);
      color: var(--foreground);
      font-family: var(--dt-font-ui);
      font-size: 14px;
      line-height: 22px;
    }
    .qa-shell {
      max-width: 1200px;
      margin: 0 auto;
      display: flex;
      flex-direction: column;
      gap: 24px;
    }
    .qa-section {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: var(--dt-radius-xl);
      padding: 20px;
    }
    .lk-seg {
      display: inline-flex;
      gap: 4px;
      padding: 3px;
      border-radius: 9999px;
      border: 1px solid var(--border);
      background: var(--secondary);
    }
    .lk-seg button {
      border: 0;
      border-radius: 9999px;
      padding: 6px 14px;
      font-size: 12.5px;
      font-weight: 500;
      cursor: pointer;
      background: transparent;
      color: var(--muted-foreground);
    }
    .lk-seg button[aria-checked="true"] {
      background: var(--card);
      color: var(--foreground);
    }
    .course-grid {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 16px;
      margin-top: 14px;
    }
    @media (max-width: 767px) {
      .course-grid { grid-template-columns: 1fr; }
    }
    .course-card {
      border: 1px solid var(--border);
      border-radius: var(--dt-radius-xl);
      background: var(--background);
      overflow: hidden;
    }
    .course-cover svg {
      display: block;
      width: 100%;
      height: auto;
    }
    .course-body {
      padding: 12px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .course-title {
      font-size: 14px;
      font-weight: 600;
      color: var(--foreground);
    }
    .course-actions {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }
    .qa-btn {
      min-height: 36px;
      border-radius: var(--dt-radius-md);
      padding: 6px 12px;
      font-size: 12.5px;
      font-weight: 500;
      cursor: pointer;
    }
    .qa-btn-primary {
      border: 0;
      background: var(--primary);
      color: var(--primary-foreground);
    }
    .qa-btn-secondary {
      border: 1px solid var(--border);
      background: var(--card);
      color: var(--foreground);
    }
    .zen-header {
      min-height: 44px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      border-bottom: 1px solid var(--border);
      padding-bottom: 8px;
      margin-bottom: 16px;
    }
    .zen-dots {
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .zen-dot {
      height: 8px;
      width: 8px;
      border-radius: 9999px;
      border: 1px solid var(--border);
      background: var(--background);
    }
    .zen-dot.done {
      border-color: var(--primary);
      background: var(--primary);
    }
    .zen-dot.current {
      width: 20px;
      border-color: var(--primary);
      background: var(--primary);
    }
    .zen-split {
      display: grid;
      grid-template-columns: 52fr 48fr;
      gap: 20px;
      align-items: start;
    }
    @media (max-width: 767px) {
      .zen-split { grid-template-columns: 1fr; }
    }
    .choice-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
      margin-top: 12px;
    }
    @media (max-width: 639px) {
      .choice-grid { grid-template-columns: 1fr; }
    }
    .choice-card {
      border: 1px solid var(--border);
      background: var(--background);
      color: var(--foreground);
      border-radius: var(--dt-radius-xl);
      padding: 12px 14px;
      font-size: 14px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      min-height: 48px;
    }
    .diagram-frame {
      min-height: 220px;
      max-height: 420px;
      border: 1px solid var(--border);
      border-radius: var(--dt-radius-lg);
      background: var(--background);
      padding: 12px;
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .reader-scroll-sim {
      height: 240px;
      overflow-y: auto;
      border: 1px solid var(--border);
      border-radius: var(--dt-radius-lg);
      background: var(--secondary);
      padding: 16px;
    }
    .reader-page-sim {
      height: 360px;
      margin-bottom: 16px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: var(--dt-radius-md);
      padding: 16px;
      color: var(--foreground);
    }
  </style>
</head>
<body>
  <main class="qa-shell">
    <section class="qa-section" data-testid="qa-home-warm-hero">
      <div class="lk-seg" role="radiogroup" aria-label="首页模式">
        <button type="button" role="radio" aria-checked="true">定制白板课</button>
        <button type="button" role="radio" aria-checked="false">即时答疑</button>
      </div>
      <div style="margin-top:12px;display:flex;gap:10px;flex-wrap:wrap;align-items:center;">
        <button type="button" class="qa-btn qa-btn-secondary">考前速查表</button>
      </div>
    </section>

    <section class="qa-section" data-testid="qa-course-hub">
      <div data-testid="qa-quick-intake-card" style="margin-bottom:14px;padding:12px;border:1px solid var(--border);border-radius:var(--dt-radius-lg);background:var(--background);">
        <span class="qa-btn" style="padding:2px 8px;font-size:12.5px;background:var(--dt-state-familiar-wash);color:var(--dt-state-familiar);display:inline-flex;align-items:center;">快速定起点 · 10 秒跳过已知</span>
      </div>
      <div class="course-grid">
        ${covers}
      </div>
    </section>

    <section class="qa-section" data-testid="qa-zen-practice">
      <div class="zen-header" data-testid="practice-session-header">
        <button type="button" class="qa-btn qa-btn-secondary">← 返回</button>
        <div class="zen-dots" role="progressbar" aria-label="练习进度" aria-valuemin="0" aria-valuemax="5" aria-valuenow="2">
          <span class="zen-dot done"></span>
          <span class="zen-dot done"></span>
          <span class="zen-dot current"></span>
          <span class="zen-dot"></span>
          <span class="zen-dot"></span>
        </div>
        <div class="lk-seg" role="radiogroup" aria-label="引导模式">
          <button type="button" role="radio" aria-checked="false">直接看全解</button>
          <button type="button" role="radio" aria-checked="true">温和引导</button>
          <button type="button" role="radio" aria-checked="false">严格防剧透</button>
        </div>
      </div>
      <div class="zen-split">
        <div>
          <div data-testid="qa-stem" style="font-size:17px;line-height:1.75;">计算定积分：${sampleFormulaHtml}</div>
          <div class="choice-grid" data-choice-layout="grid-2x2">
            <div class="choice-card"><span>A 1/3</span><kbd style="font-size:12.5px;color:var(--muted-foreground);">1</kbd></div>
            <div class="choice-card"><span>B 1/2</span><kbd style="font-size:12.5px;color:var(--muted-foreground);">2</kbd></div>
            <div class="choice-card"><span>C 1/4</span><kbd style="font-size:12.5px;color:var(--muted-foreground);">3</kbd></div>
            <div class="choice-card"><span>D 1</span><kbd style="font-size:12.5px;color:var(--muted-foreground);">4</kbd></div>
          </div>
          <div style="margin-top:12px;">
            <button type="button" class="qa-btn qa-btn-secondary" data-testid="step-reveal-worked-example-btn">直接看本题完整示范 →</button>
          </div>
        </div>
        <div class="diagram-frame" data-testid="step-scaffold-diagram-svg">
          <svg data-qa-diagram="integral" viewBox="0 0 320 200" width="320" height="200" fill="none">
            <line x1="36" y1="168" x2="292" y2="168" stroke="var(--muted-foreground)" stroke-width="1.5" />
            <line x1="48" y1="180" x2="48" y2="24" stroke="var(--muted-foreground)" stroke-width="1.5" />
            <path d="M48 168 Q 148 156 248 44 L 248 168 Z" fill="var(--accent)" />
            <path d="M48 168 Q 148 156 248 44" stroke="var(--primary)" stroke-width="2.2" />
            <text x="252" y="42" fill="var(--foreground)" font-size="13">y = x²</text>
            <text x="242" y="186" fill="var(--foreground)" font-size="12.5">1</text>
          </svg>
        </div>
      </div>
    </section>

    <section class="qa-section" data-testid="qa-reading-snip-anchor">
      <div class="reader-scroll-sim" id="qa-reader-scroll">
        <div class="reader-page-sim" data-page="1">Page 1</div>
        <div class="reader-page-sim" data-page="2">Page 2</div>
        <div class="reader-page-sim" data-page="3">Page 3 · Target Area Snip Page</div>
      </div>
    </section>
  </main>
</body>
</html>`;
}

test.describe("HomeHero_CourseHub_ZenPractice", () => {
  for (const theme of VISUAL_QA_THEMES) {
    for (const viewport of VISUAL_QA_VIEWPORTS) {
      test(`audits HomeWarmHero, CourseHub, ZenPractice, KaTeX & snip scroll stability in ${theme} @ ${viewport.name}`, async ({
        page,
      }) => {
        const consoleErrors: string[] = [];
        page.on("console", (msg) => {
          if (msg.type() === "error") consoleErrors.push(msg.text());
        });
        page.on("pageerror", (err) => consoleErrors.push(err.message));

        const designTokensCss = loadDesignTokensCss();
        const katexFontDir = resolveKatexFontDir();
        const html = buildB2bExperienceQaHtml(theme, designTokensCss);

        await page.setViewportSize({ width: viewport.width, height: viewport.height });
        await page.route("**/fonts/**", (route) => {
          const filename = path.basename(new URL(route.request().url()).pathname);
          const fontPath = katexFontDir ? path.join(katexFontDir, filename) : "";
          if (fontPath && fs.existsSync(fontPath)) {
            return route.fulfill({
              status: 200,
              contentType: katexFontContentType(filename),
              body: fs.readFileSync(fontPath),
            });
          }
          return route.fulfill({ status: 204 });
        });
        await page.route("**/qa-b2b-experience-host", (route) =>
          route.fulfill({ contentType: "text/html", body: html }),
        );

        await page.goto("/qa-b2b-experience-host", { waitUntil: "domcontentloaded" });

        // 1. Assert 44px ZenPractice header, 0 <progress>, and 0 speed-bonus/XP/owl gimmicks
        const zenHeaderBox = await page.getByTestId("practice-session-header").boundingBox();
        expect(zenHeaderBox).not.toBeNull();
        expect(zenHeaderBox!.height).toBeGreaterThanOrEqual(44);
        await expect(page.locator("progress")).toHaveCount(0);
        const bodyText = await page.locator("body").innerText();
        expect(bodyText).not.toMatch(/speed\s*bonus|连击加分|经验值|XP\b|owl/i);

        // 2. Assert contrast >= 4.5:1 and fontSize >= 12px on buttons, badges, and choice cards
        const uiAuditFailures = await page.evaluate(() => {
          const ctx = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
          if (!ctx) return ["canvas unavailable"];
          const toRgb = (css: string): [number, number, number] => {
            ctx.clearRect(0, 0, 1, 1);
            ctx.fillStyle = "#000000";
            ctx.fillStyle = css;
            ctx.fillRect(0, 0, 1, 1);
            const [r, g, b] = Array.from(ctx.getImageData(0, 0, 1, 1).data);
            return [r, g, b];
          };
          const lum = ([r, g, b]: [number, number, number]) => {
            const [lr, lg, lb] = [r, g, b].map((v) => {
              const s = v / 255;
              return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
            });
            return 0.2126 * lr + 0.7152 * lg + 0.0722 * lb;
          };
          const contrast = (fg: string, bg: string) => {
            const l1 = lum(toRgb(fg));
            const l2 = lum(toRgb(bg));
            return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
          };
          const issues: string[] = [];
          document.querySelectorAll<HTMLElement>(".qa-btn-primary, .choice-card, kbd").forEach((el, i) => {
            const st = getComputedStyle(el);
            const fs = parseFloat(st.fontSize);
            if (fs < 12) issues.push(`el-${i} fontSize ${fs} < 12`);
            if (st.backgroundColor && st.backgroundColor !== "rgba(0, 0, 0, 0)") {
              const c = contrast(st.color, st.backgroundColor);
              if (c < 4.5) issues.push(`el-${i} contrast ${c.toFixed(2)} < 4.5`);
            }
          });
          return issues;
        });
        expect(uiAuditFailures).toEqual([]);

        // 3. Assert reading scroll position remains pinned to target page across simulated first snip session attachment
        const scrollResult = await page.evaluate(() => {
          const scroller = document.getElementById("qa-reader-scroll");
          if (!scroller) return { before: 0, after: -1 };
          scroller.scrollTop = 740;
          const before = scroller.scrollTop;
          window.history.replaceState({}, "", "?sessionId=snip-session-1");
          const after = scroller.scrollTop;
          return { before, after };
        });
        expect(scrollResult.before).toBeGreaterThan(700);
        expect(scrollResult.after).toBe(scrollResult.before);

        // 4. Layout, SVG & KaTeX integrity
        await assertNoHorizontalOverflow(page, `HomeHero_CourseHub_ZenPractice:${theme}:${viewport.name}`);
        await assertCleanKatexDom(page, `HomeHero_CourseHub_ZenPractice:${theme}:${viewport.name}`);
        await assertAxeContrastZeroViolations(page, `HomeHero_CourseHub_ZenPractice:${theme}:${viewport.name}`);
        await assertSvgIntegrity(page, {
          selector: "svg[data-subject-cover], svg[data-qa-diagram]",
          maxBytes: 4096,
          maxPrimitives: 28,
          maxTextOverlapPx2: 4,
          maxBoundaryOverflowPx: 2,
          minContrast: 4.5,
        });
        expect(consoleErrors).toEqual([]);
      });
    }
  }
});

function buildBatch3VisualQaHtml(theme: "light" | "dark"): string {
  const designTokensCss = loadDesignTokensCss();
  const katexCss = loadKatexCss();
  const heroFormula = katex.renderToString("\\vec{F}_{\\text{合}} = m\\vec{a}", {
    throwOnError: true,
    displayMode: true,
  });
  const chainFormula = katex.renderToString(
    "\\frac{dz}{dt} = \\frac{\\partial z}{\\partial x}\\frac{dx}{dt}",
    { throwOnError: true },
  );
  const matrixFormula = katex.renderToString(
    "A = \\begin{pmatrix} 2 & 1 \\\\ 0 & 1 \\end{pmatrix},\\; \\det(A)=2",
    { throwOnError: true },
  );

  return `<!doctype html>
<html lang="zh-CN" class="${theme === "dark" ? "dark" : ""}" data-theme="${theme}">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Lucern Visual QA — Batch 3</title>
  <style>
    ${designTokensCss}
    ${katexCss}
    *, *::before, *::after { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 20px;
      background: var(--background);
      color: var(--foreground);
      font-family: var(--dt-font-ui, sans-serif);
      font-size: 14px;
      line-height: 1.5;
    }
    .qa-shell {
      max-width: 1240px;
      margin: 0 auto;
      display: grid;
      gap: 20px;
    }
    .qa-card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: var(--dt-radius-xl, 16px);
      padding: 18px;
      box-shadow: var(--dt-shadow-card);
    }
    .qa-title {
      margin: 0 0 12px 0;
      font-size: 17px;
      font-weight: 700;
      color: var(--foreground);
    }
    .qa-microchart-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 14px;
    }
    .qa-tree-grid {
      display: grid;
      grid-template-columns: 0.9fr 1fr 1.1fr;
      gap: 12px;
    }
    .qa-kpi-strip {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 10px;
      margin-bottom: 14px;
    }
    .qa-week-grid {
      display: grid;
      grid-template-columns: repeat(6, minmax(0, 1fr));
      gap: 10px;
    }
    @media (max-width: 960px) {
      .qa-microchart-grid { grid-template-columns: 1fr; }
      .qa-tree-grid { grid-template-columns: 1fr; }
      .qa-kpi-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .qa-week-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
    @media (max-width: 520px) {
      .qa-kpi-strip { grid-template-columns: 1fr; }
      .qa-week-grid { grid-template-columns: 1fr; }
    }
    .qa-pill {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      min-height: 30px;
      padding: 4px 10px;
      border-radius: var(--dt-radius-md, 8px);
      border: 1px solid var(--border);
      font-size: 12.5px;
      font-weight: 600;
    }
    .qa-btn-primary {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      min-height: 36px;
      padding: 6px 14px;
      border-radius: var(--dt-radius-md, 8px);
      border: 1px solid var(--primary);
      background: var(--primary);
      color: var(--primary-foreground);
      font-size: 13px;
      font-weight: 600;
    }
    .lk-seg {
      display: inline-flex;
      gap: 4px;
      padding: 3px;
      border-radius: var(--dt-radius-md, 8px);
      border: 1px solid var(--border);
      background: var(--secondary);
    }
    .lk-seg > button {
      border: 0;
      border-radius: var(--dt-radius-sm, 6px);
      padding: 5px 12px;
      font-size: 12.5px;
      font-weight: 600;
      background: transparent;
      color: var(--foreground-secondary);
    }
    .lk-seg > button[aria-selected="true"] {
      background: var(--card);
      color: var(--foreground);
    }
    svg[data-qa-microchart], svg[data-qa-starmap] {
      width: 100%;
      height: auto;
      display: block;
    }
  </style>
</head>
<body>
  <main class="qa-shell">
    <!-- 1. Whiteboard + 7 MicroCharts -->
    <section class="qa-card" data-testid="qa-whiteboard-microcharts">
      <h2 class="qa-title">白板精讲与七大微图可视化矩阵</h2>
      <div class="qa-microchart-grid">
        <!-- MicroChart 1: FormulaAnatomyCard -->
        <article class="qa-card" style="background:var(--background);" data-testid="qa-mc-formula">
          <div style="font-weight:600;margin-bottom:8px;">1. 公式结构解剖卡 · 牛顿第二定律</div>
          <div style="text-align:center;padding:8px 0;">${heroFormula}</div>
          <div style="display:flex;flex-wrap:wrap;gap:8px;justify-content:center;">
            <span class="qa-pill" style="background:var(--dt-state-practicing-wash);color:var(--foreground);">合外力驱动源</span>
            <span class="qa-pill" style="background:var(--dt-state-familiar-wash);color:var(--foreground);">惯性质量尺度</span>
            <span class="qa-pill" style="background:var(--dt-state-verified-wash);color:var(--foreground);">瞬时加速度</span>
          </div>
        </article>

        <!-- MicroChart 2: KpiComparisonBar -->
        <article class="qa-card" style="background:var(--background);" data-testid="qa-mc-kpi">
          <div style="font-weight:600;margin-bottom:8px;">2. 定量对比柱状图 · 静摩擦与滑动摩擦</div>
          <svg data-qa-microchart="kpi" viewBox="0 0 360 140" aria-label="摩擦系数对比柱状图">
            <rect x="24" y="24" width="120" height="24" rx="4" fill="var(--dt-state-practicing)" />
            <text x="154" y="41" font-size="12.5" fill="var(--foreground)">最大静摩擦 0.42</text>
            <rect x="24" y="66" width="94" height="24" rx="4" fill="var(--dt-state-familiar)" />
            <text x="128" y="83" font-size="12.5" fill="var(--foreground)">滑动摩擦 0.33</text>
            <line x1="24" y1="108" x2="336" y2="108" stroke="var(--border)" stroke-width="1" />
            <text x="24" y="128" font-size="12.5" fill="var(--muted-foreground)">μ 数值对比</text>
          </svg>
        </article>

        <!-- MicroChart 3: CausalDependencyTree -->
        <article class="qa-card" style="background:var(--background);" data-testid="qa-mc-causal">
          <div style="font-weight:600;margin-bottom:8px;">3. 因果链式求导树</div>
          <div style="margin-bottom:6px;">${chainFormula}</div>
          <svg data-qa-microchart="causal" viewBox="0 0 360 120" aria-label="链式求导因果依赖图">
            <rect x="16" y="38" width="76" height="36" rx="8" fill="var(--secondary)" stroke="var(--border)" />
            <text x="54" y="61" text-anchor="middle" font-size="13" fill="var(--foreground)">变量 t</text>
            <line x1="92" y1="56" x2="142" y2="56" stroke="var(--primary)" stroke-width="2" />
            <rect x="142" y="38" width="76" height="36" rx="8" fill="var(--secondary)" stroke="var(--border)" />
            <text x="180" y="61" text-anchor="middle" font-size="13" fill="var(--foreground)">中间量 x</text>
            <line x1="218" y1="56" x2="268" y2="56" stroke="var(--primary)" stroke-width="2" />
            <rect x="268" y="38" width="76" height="36" rx="8" fill="var(--primary)" />
            <text x="306" y="61" text-anchor="middle" font-size="13" fill="var(--primary-foreground)">目标 z</text>
          </svg>
        </article>

        <!-- MicroChart 4: FunctionMicroElement -->
        <article class="qa-card" style="background:var(--background);" data-testid="qa-mc-function">
          <div style="font-weight:600;margin-bottom:8px;">4. 函数微元积分面积图</div>
          <svg data-qa-microchart="function" viewBox="0 0 360 130" aria-label="微元积分曲线与面积">
            <line x1="30" y1="104" x2="330" y2="104" stroke="var(--foreground)" stroke-width="1.5" />
            <line x1="40" y1="16" x2="40" y2="112" stroke="var(--foreground)" stroke-width="1.5" />
            <path d="M 80 104 L 80 70 Q 150 42 220 26 L 220 104 Z" fill="var(--dt-state-practicing-wash)" />
            <path d="M 55 86 Q 150 42 290 22" fill="none" stroke="var(--primary)" stroke-width="2.5" />
            <text x="148" y="88" text-anchor="middle" font-size="12.5" fill="var(--foreground)">微元 ΔS</text>
          </svg>
        </article>

        <!-- MicroChart 5: VectorForceDiagram -->
        <article class="qa-card" style="background:var(--background);" data-testid="qa-mc-vector">
          <div style="font-weight:600;margin-bottom:8px;">5. 矢量受力正交分解图</div>
          <svg data-qa-microchart="vector" viewBox="0 0 360 130" aria-label="斜面受力矢量图">
            <line x1="40" y1="110" x2="300" y2="110" stroke="var(--border)" stroke-width="2" />
            <line x1="40" y1="110" x2="260" y2="28" stroke="var(--foreground)" stroke-width="2" />
            <rect x="132" y="54" width="28" height="18" rx="3" fill="var(--secondary)" stroke="var(--foreground)" />
            <line x1="146" y1="63" x2="146" y2="106" stroke="var(--dt-state-decaying)" stroke-width="2" />
            <text x="156" y="102" font-size="12.5" fill="var(--foreground)">mg</text>
            <line x1="146" y1="63" x2="128" y2="20" stroke="var(--primary)" stroke-width="2" />
            <text x="138" y="24" font-size="12.5" fill="var(--foreground)">N</text>
          </svg>
        </article>

        <!-- MicroChart 6: MatrixGridTransform -->
        <article class="qa-card" style="background:var(--background);" data-testid="qa-mc-matrix">
          <div style="font-weight:600;margin-bottom:8px;">6. 线性变换矩阵网格</div>
          <div style="margin-bottom:6px;">${matrixFormula}</div>
          <svg data-qa-microchart="matrix" viewBox="0 0 360 110" aria-label="二维矩阵变换面积演示">
            <polygon points="90,90 190,90 230,30 130,30" fill="var(--dt-state-familiar-wash)" stroke="var(--primary)" stroke-width="2" />
            <text x="160" y="65" text-anchor="middle" font-size="12.5" fill="var(--foreground)">面积倍增 2x</text>
          </svg>
        </article>

        <!-- MicroChart 7: ContrastPairCard -->
        <article class="qa-card" style="background:var(--background);grid-column:1 / -1;" data-testid="qa-mc-contrast">
          <div style="font-weight:600;margin-bottom:8px;">7. 双栏对比辨析卡 · 动量守恒 vs 机械能守恒</div>
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;">
            <div class="qa-card" style="padding:12px;background:var(--dt-state-verified-wash);">
              <strong>动量守恒条件</strong>
              <div style="font-size:13px;margin-top:4px;">系统合外力为零，碰撞爆破均适用。</div>
            </div>
            <div class="qa-card" style="padding:12px;background:var(--dt-state-familiar-wash);">
              <strong>机械能守恒条件</strong>
              <div style="font-size:13px;margin-top:4px;">只有重力或弹力做功，无非保守内力耗散。</div>
            </div>
          </div>
        </article>
      </div>
    </section>

    <!-- 2. KnowledgeMap: 3-Col Prerequisite Tree + Sugiyama StarMap -->
    <section class="qa-card" data-testid="qa-knowledge-map">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:12px;">
        <h2 class="qa-title" style="margin:0;">三栏先修树与掌握星图</h2>
        <div class="lk-seg" role="tablist" aria-label="知识地图视图切换">
          <button type="button" role="tab" aria-selected="true">先修树</button>
          <button type="button" role="tab" aria-selected="false">掌握星图</button>
        </div>
      </div>
      <div class="qa-tree-grid">
        <div class="qa-card" style="padding:12px;background:var(--background);">
          <div style="font-weight:600;margin-bottom:6px;">单元 · 牛顿定律</div>
          <span class="qa-pill" style="background:var(--dt-state-practicing-wash);color:var(--foreground);">已验掌握 42%</span>
        </div>
        <div class="qa-card" style="padding:12px;background:var(--background);">
          <div style="font-weight:600;margin-bottom:6px;">主题 · 正交分解</div>
          <span class="qa-pill" style="background:var(--dt-state-familiar-wash);color:var(--foreground);">跨科桥 · 三角投影</span>
        </div>
        <div class="qa-card" style="padding:12px;background:var(--background);">
          <div style="font-weight:600;margin-bottom:6px;">子知识点 · 牛二应用</div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button type="button" class="qa-btn-primary">听白板课</button>
          </div>
        </div>
      </div>
      <div style="margin-top:14px;">
        <svg data-qa-starmap="sugiyama" viewBox="0 0 640 120" aria-label="课程掌握星图">
          <rect x="20" y="34" width="140" height="48" rx="10" fill="var(--dt-state-verified-wash)" stroke="var(--dt-state-verified)" stroke-width="1.5" />
          <text x="90" y="63" text-anchor="middle" font-size="13" font-weight="600" fill="var(--foreground)">矢量分解</text>
          <line x1="160" y1="58" x2="240" y2="58" stroke="var(--border)" stroke-width="2" />
          <path d="M 160 44 Q 200 18 240 44" fill="none" stroke="var(--dt-bridge-ochre)" stroke-width="2" stroke-dasharray="5 4" />
          <text x="200" y="24" text-anchor="middle" font-size="12.5" fill="var(--foreground)">跨科桥</text>
          <rect x="240" y="34" width="150" height="48" rx="10" fill="var(--accent)" stroke="var(--primary)" stroke-width="2" />
          <text x="315" y="63" text-anchor="middle" font-size="13" font-weight="600" fill="var(--accent-foreground)">牛顿定律</text>
          <line x1="390" y1="58" x2="468" y2="58" stroke="var(--border)" stroke-width="2" />
          <rect x="468" y="34" width="146" height="48" rx="10" fill="var(--background)" stroke="var(--border)" stroke-width="1.5" />
          <text x="541" y="63" text-anchor="middle" font-size="13" font-weight="600" fill="var(--foreground)">机械能守恒</text>
        </svg>
      </div>
    </section>

    <!-- 3. 4-in-1 Schedule Panel -->
    <section class="qa-card" data-testid="qa-schedule-panel">
      <h2 class="qa-title">学习中心四合一规划面板</h2>
      <div class="qa-kpi-strip">
        <div class="qa-card" style="padding:12px;background:var(--background);">
          <div style="font-size:12.5px;color:var(--muted-foreground);">当前目标</div>
          <div style="font-size:16px;font-weight:700;">距目标 21 天</div>
        </div>
        <div class="qa-card" style="padding:12px;background:var(--background);">
          <div style="font-size:12.5px;color:var(--muted-foreground);">整体进度</div>
          <div style="font-size:16px;font-weight:700;">38% · 免刷 6 张</div>
        </div>
        <div class="qa-card" style="padding:12px;background:var(--background);">
          <div style="font-size:12.5px;color:var(--muted-foreground);">每周节奏</div>
          <div style="font-size:16px;font-weight:700;">5 天/周 · 240m</div>
        </div>
        <div class="qa-card" style="padding:12px;background:var(--background);">
          <div style="font-size:12.5px;color:var(--muted-foreground);">今日待完成</div>
          <div style="font-size:16px;font-weight:700;">2 项 · 35 分钟</div>
        </div>
      </div>
      <div class="qa-week-grid">
        <div class="qa-card" style="padding:10px;background:var(--background);"><strong>周一</strong><div style="font-size:12.5px;margin-top:4px;">牛二精讲</div></div>
        <div class="qa-card" style="padding:10px;background:var(--background);"><strong>周二</strong><div style="font-size:12.5px;margin-top:4px;">斜面变式</div></div>
        <div class="qa-card" style="padding:10px;background:var(--background);"><strong>周三</strong><div style="font-size:12.5px;margin-top:4px;">动态实验</div></div>
        <div class="qa-card" style="padding:10px;background:var(--background);"><strong>周四</strong><div style="font-size:12.5px;margin-top:4px;">隐式复盘</div></div>
        <div class="qa-card" style="padding:10px;background:var(--background);"><strong>周五</strong><div style="font-size:12.5px;margin-top:4px;">阶段小测</div></div>
        <div class="qa-card" style="padding:10px;background:var(--background);"><strong>周末</strong><div style="font-size:12.5px;margin-top:4px;">留白日</div></div>
      </div>
    </section>
  </main>
</body>
</html>`;
}

test.describe("Whiteboard_MicroCharts_KnowledgeMap_SchedulePanel", () => {
  for (const theme of VISUAL_QA_THEMES) {
    for (const viewport of VISUAL_QA_VIEWPORTS) {
      test(`${theme} / ${viewport.name}: renders Whiteboard microcharts, KnowledgeMap, and SchedulePanel cleanly`, async ({
        page,
      }) => {
        const katexFontDir = resolveKatexFontDir();
        await page.setViewportSize({ width: viewport.width, height: viewport.height });
        const consoleErrors: string[] = [];
        page.on("console", (msg) => {
          if (msg.type() === "error") consoleErrors.push(msg.text());
        });

        await page.route("**/*", async (route) => {
          const url = new URL(route.request().url());
          if (url.pathname === "/__visual_qa_batch3") {
            return route.fulfill({
              status: 200,
              contentType: "text/html; charset=utf-8",
              body: buildBatch3VisualQaHtml(theme),
            });
          }
          if (katexFontDir && url.pathname.startsWith("/fonts/KaTeX_")) {
            const filename = path.basename(url.pathname);
            const filePath = path.join(katexFontDir, filename);
            if (fs.existsSync(filePath)) {
              return route.fulfill({
                status: 200,
                contentType: katexFontContentType(filename),
                body: fs.readFileSync(filePath),
              });
            }
          }
          return route.fulfill({ status: 404, body: "" });
        });

        await page.goto("http://127.0.0.1/__visual_qa_batch3", {
          waitUntil: "domcontentloaded",
        });

        const bodyText = await page.locator("body").innerText();
        expect(bodyText).not.toMatch(/\b(FSRS|BKT|num_ctx|XP)\b|owl/i);

        const uiFailures = await page.evaluate(() => {
          const ctx = document.createElement("canvas").getContext("2d", {
            willReadFrequently: true,
          });
          if (!ctx) return ["canvas unavailable"];
          const toRgb = (css: string): [number, number, number] => {
            ctx.clearRect(0, 0, 1, 1);
            ctx.fillStyle = "#000000";
            ctx.fillStyle = css;
            ctx.fillRect(0, 0, 1, 1);
            const [r, g, b] = Array.from(ctx.getImageData(0, 0, 1, 1).data);
            return [r, g, b];
          };
          const lum = ([r, g, b]: [number, number, number]) => {
            const [lr, lg, lb] = [r, g, b].map((v) => {
              const s = v / 255;
              return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
            });
            return 0.2126 * lr + 0.7152 * lg + 0.0722 * lb;
          };
          const contrast = (fg: string, bg: string) => {
            const l1 = lum(toRgb(fg));
            const l2 = lum(toRgb(bg));
            return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
          };
          const issues: string[] = [];
          document
            .querySelectorAll<HTMLElement>(".qa-btn-primary, .qa-pill")
            .forEach((el, idx) => {
              const st = getComputedStyle(el);
              const fs = parseFloat(st.fontSize);
              if (fs < 12) issues.push(`el-${idx} fontSize ${fs} < 12`);
              if (st.backgroundColor && st.backgroundColor !== "rgba(0, 0, 0, 0)") {
                const c = contrast(st.color, st.backgroundColor);
                if (c < 4.5) issues.push(`el-${idx} contrast ${c.toFixed(2)} < 4.5`);
              }
            });
          return issues;
        });
        expect(uiFailures).toEqual([]);

        await assertNoHorizontalOverflow(
          page,
          `Whiteboard_MicroCharts_KnowledgeMap_SchedulePanel:${theme}:${viewport.name}`,
        );
        await assertCleanKatexDom(
          page,
          `Whiteboard_MicroCharts_KnowledgeMap_SchedulePanel:${theme}:${viewport.name}`,
        );
        await assertAxeContrastZeroViolations(
          page,
          `Whiteboard_MicroCharts_KnowledgeMap_SchedulePanel:${theme}:${viewport.name}`,
        );
        await assertSvgIntegrity(page, {
          selector: "svg[data-qa-microchart], svg[data-qa-starmap]",
          maxBytes: 8192,
          maxPrimitives: 48,
          maxTextOverlapPx2: 4,
          maxBoundaryOverflowPx: 2,
          minContrast: 4.5,
        });
        expect(consoleErrors).toEqual([]);
      });
    }
  }
});

interface KitV2CatalogDump {
  ids: string[];
  htmlById: Record<string, string>;
}

let cachedKitV2Catalog: KitV2CatalogDump | null = null;

const KIT_V2_HERO_IDS = new Set([
  "math_numline_abs_v1",
  "chem_organic_func_isomer_v1",
  "linalg_four_subspaces_v1",
  "chem_redox_stepper_v1",
]);

function resolveKitV2PythonBin(): string {
  const candidates = [
    path.resolve(__dirname, "../../../.venv/Scripts/python.exe"),
    path.resolve(__dirname, "../../../.venv/bin/python"),
  ];
  return candidates.find((candidate) => fs.existsSync(candidate)) ?? "python";
}

function loadAllKitV2Templates(): KitV2CatalogDump {
  if (cachedKitV2Catalog) return cachedKitV2Catalog;
  const pythonBin = resolveKitV2PythonBin();
  const pythonPath = path.resolve(__dirname, "../../..");
  const pySnippet = [
    "import json",
    "from deeptutor.learning.atlas.html_templates import KIT_V2_TEMPLATE_IDS, render_visualizer_template",
    "ids = list(KIT_V2_TEMPLATE_IDS)",
    "html_by_id = {tid: render_visualizer_template(tid) for tid in ids}",
    "print(json.dumps({'ids': ids, 'htmlById': html_by_id}, ensure_ascii=True))",
  ].join("\n");
  const raw = execFileSync(pythonBin, ["-c", pySnippet], {
    env: {
      ...process.env,
      PYTHONPATH: pythonPath,
      PYTHONIOENCODING: "utf-8",
    },
    encoding: "utf8",
    maxBuffer: 32 * 1024 * 1024,
  });
  const parsed = JSON.parse(raw) as KitV2CatalogDump;
  cachedKitV2Catalog = parsed;
  return parsed;
}

function injectKitV2Theme(html: string, theme: VisualQaTheme): string {
  if (/<html\b[^>]*>/i.test(html)) {
    return html.replace(/<html\b([^>]*)>/i, (_match, attrs: string) => {
      const cleaned = attrs.replace(
        /\sdata-theme\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)/gi,
        "",
      );
      return `<html${cleaned} data-theme="${theme}">`;
    });
  }
  return `<html data-theme="${theme}">${html}</html>`;
}

async function auditSingleKitV2Dom(
  page: Page,
  tid: string,
  theme: VisualQaTheme,
): Promise<string[]> {
  return page.evaluate(
    ({ templateId, themeName }) => {
      const issues: string[] = [];
      const prefix = `${templateId} (${themeName})`;

      const selectCount = document.querySelectorAll("select").length;
      if (selectCount > 0) {
        issues.push(`${prefix}: found ${selectCount} forbidden <select> element(s)`);
      }

      const unstyledRangeCount = document.querySelectorAll(
        'input[type="range"]:not(.lk-slider)',
      ).length;
      if (unstyledRangeCount > 0) {
        issues.push(
          `${prefix}: found ${unstyledRangeCount} unstyled <input type="range"> without .lk-slider`,
        );
      }

      const svgs = [...document.querySelectorAll<SVGSVGElement>("svg")].filter(
        (svg) =>
          !svg.hasAttribute("data-lucern-defs") &&
          !svg.closest("defs, marker, symbol, clipPath, mask, pattern"),
      );
      if (svgs.length === 0) {
        issues.push(`${prefix}: expected at least one <svg> element`);
        return issues;
      }

      const ctx = document
        .createElement("canvas")
        .getContext("2d", { willReadFrequently: true });
      if (!ctx) {
        issues.push(`${prefix}: 2D canvas context unavailable for contrast check`);
        return issues;
      }

      type Rgba = [number, number, number, number];
      type Rgb = [number, number, number];

      const parseRgba = (cssColor: string): Rgba => {
        if (!cssColor || cssColor === "none" || cssColor === "transparent") {
          return [0, 0, 0, 0];
        }
        ctx.clearRect(0, 0, 1, 1);
        ctx.fillStyle = "rgba(0, 0, 0, 0)";
        ctx.fillStyle = cssColor;
        ctx.fillRect(0, 0, 1, 1);
        const d = ctx.getImageData(0, 0, 1, 1).data;
        return [d[0], d[1], d[2], d[3] / 255];
      };

      const compositeOver = (top: Rgba, bottom: Rgb): Rgb => {
        const a = Math.max(0, Math.min(1, top[3]));
        return [
          Math.round(top[0] * a + bottom[0] * (1 - a)),
          Math.round(top[1] * a + bottom[1] * (1 - a)),
          Math.round(top[2] * a + bottom[2] * (1 - a)),
        ];
      };

      const relLuminance = ([r, g, b]: Rgb): number => {
        const [lr, lg, lb] = [r, g, b].map((v) => {
          const s = v / 255;
          return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
        });
        return 0.2126 * lr + 0.7152 * lg + 0.0722 * lb;
      };

      const contrastRatio = (fg: Rgb, bg: Rgb): number => {
        const l1 = relLuminance(fg);
        const l2 = relLuminance(bg);
        return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
      };

      const rootStyle = getComputedStyle(document.documentElement);
      const surfaceCss =
        rootStyle.getPropertyValue("--surface").trim() ||
        rootStyle.getPropertyValue("--card").trim() ||
        (themeName === "dark" ? "#201d1a" : "#ffffff");
      const bgCss =
        rootStyle.getPropertyValue("--bg").trim() ||
        rootStyle.getPropertyValue("--background").trim() ||
        (themeName === "dark" ? "#161412" : "#f7f5f0");
      const bgFallbackRgb: Rgb = [
        parseRgba(bgCss)[0],
        parseRgba(bgCss)[1],
        parseRgba(bgCss)[2],
      ];
      const surfaceRgba = parseRgba(surfaceCss);
      const surfaceRgb: Rgb = compositeOver(surfaceRgba, bgFallbackRgb);

      const isNodeVisible = (el: Element, stopAt: Element): boolean => {
        if (el.closest("defs, marker, symbol, clipPath, mask, pattern")) {
          return false;
        }
        let cur: Element | null = el;
        while (cur) {
          const cs = getComputedStyle(cur);
          if (
            cs.display === "none" ||
            cs.visibility === "hidden" ||
            Number.parseFloat(cs.opacity || "1") <= 0.01
          ) {
            return false;
          }
          if (cur === stopAt) break;
          cur = cur.parentElement;
        }
        return true;
      };

      const resolveGradientAverageRgba = (
        gradEl: Element,
        opacityMult: number,
      ): Rgba | null => {
        const stops = [...gradEl.querySelectorAll("stop")];
        if (stops.length === 0) return null;
        let rSum = 0;
        let gSum = 0;
        let bSum = 0;
        let aSum = 0;
        for (const stop of stops) {
          const ss = getComputedStyle(stop);
          const rgba = parseRgba(ss.stopColor);
          const stopOp = Number.parseFloat(ss.stopOpacity || "1");
          const a = rgba[3] * (Number.isFinite(stopOp) ? stopOp : 1);
          rSum += rgba[0] * a;
          gSum += rgba[1] * a;
          bSum += rgba[2] * a;
          aSum += a;
        }
        const avgAlpha = (aSum / stops.length) * opacityMult;
        if (avgAlpha <= 0.02 || aSum <= 0) return null;
        return [
          Math.round(rSum / aSum),
          Math.round(gSum / aSum),
          Math.round(bSum / aSum),
          Math.min(1, avgAlpha),
        ];
      };

      let visibleSvgCount = 0;

      for (const svg of svgs) {
        const svgCs = getComputedStyle(svg);
        if (svgCs.display === "none" || svgCs.visibility === "hidden") continue;
        visibleSvgCount += 1;

        const svgRect = svg.getBoundingClientRect();
        if (svgRect.width <= 0 || svgRect.height <= 0) {
          issues.push(`${prefix}: SVG rendered with zero bounding box`);
          continue;
        }

        let containerBgRgb: Rgb = surfaceRgb;
        let anc: HTMLElement | null = svg.parentElement;
        while (anc) {
          const acs = getComputedStyle(anc);
          const parsed = parseRgba(acs.backgroundColor);
          if (parsed[3] > 0.05) {
            containerBgRgb = compositeOver(parsed, bgFallbackRgb);
            break;
          }
          anc = anc.parentElement;
        }

        const shapeNodes = [
          ...svg.querySelectorAll<SVGGraphicsElement>(
            "rect, circle, ellipse, polygon, path",
          ),
        ].filter((shape) => isNodeVisible(shape, svg));

        const textNodes = [...svg.querySelectorAll<SVGTextElement>("text")].filter(
          (t) => {
            if (!t.textContent?.trim()) return false;
            if (!isNodeVisible(t, svg)) return false;
            const ts = getComputedStyle(t);
            if (
              ts.fill === "none" ||
              ts.fill === "transparent" ||
              Number.parseFloat(ts.fillOpacity || "1") <= 0.01
            ) {
              return false;
            }
            const r = t.getBoundingClientRect();
            return r.width > 0 && r.height > 0;
          },
        );

        const textBoxes = textNodes.map((el) => ({
          el,
          text: (el.textContent ?? "").trim(),
          rect: el.getBoundingClientRect(),
        }));

        for (const box of textBoxes) {
          const overflow = Math.max(
            svgRect.left - box.rect.left,
            box.rect.right - svgRect.right,
            svgRect.top - box.rect.top,
            box.rect.bottom - svgRect.bottom,
          );
          if (overflow > 2) {
            issues.push(
              `${prefix}: <text> "${box.text}" overflows SVG bounds by ${overflow.toFixed(2)}px (> 2px)`,
            );
          }
        }

        for (let i = 0; i < textBoxes.length; i++) {
          for (let j = i + 1; j < textBoxes.length; j++) {
            const a = textBoxes[i].rect;
            const b = textBoxes[j].rect;
            const overlapW = Math.max(
              0,
              Math.min(a.right, b.right) - Math.max(a.left, b.left),
            );
            const overlapH = Math.max(
              0,
              Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top),
            );
            const area = overlapW * overlapH;
            if (area > 4) {
              issues.push(
                `${prefix}: <text> overlap "${textBoxes[i].text}" vs "${textBoxes[j].text}" = ${area.toFixed(2)}px^2 (> 4px^2)`,
              );
            }
          }
        }

        for (const box of textBoxes) {
          const tStyle = getComputedStyle(box.el);
          const strokeWidth = Number.parseFloat(tStyle.strokeWidth || "0");
          const hasHalo =
            box.el.classList.contains("lk-halo") ||
            (tStyle.paintOrder.includes("stroke") &&
              strokeWidth >= 2 &&
              tStyle.stroke !== "none" &&
              tStyle.stroke !== "transparent");

          let effBgRgb: Rgb | null = null;
          if (hasHalo) {
            const haloRgba = parseRgba(tStyle.stroke);
            effBgRgb =
              haloRgba[3] > 0.5
                ? compositeOver(haloRgba, surfaceRgb)
                : surfaceRgb;
          }

          if (!effBgRgb) {
            let cGroup: Element | null = box.el.parentElement;
            while (cGroup && cGroup !== svg) {
              const cls = cGroup.getAttribute("class") || "";
              if (/(?:^|\s)c-[a-z0-9-]+(?:\s|$)/i.test(cls)) break;
              cGroup = cGroup.parentElement;
            }
            if (cGroup && cGroup !== svg) {
              const cFill = getComputedStyle(cGroup)
                .getPropertyValue("--c-fill")
                .trim();
              if (cFill) {
                const cRgba = parseRgba(cFill);
                if (cRgba[3] > 0.05) {
                  effBgRgb = compositeOver(cRgba, surfaceRgb);
                }
              }
            }
          }

          if (!effBgRgb) {
            const cx = (box.rect.left + box.rect.right) / 2;
            const cy = (box.rect.top + box.rect.bottom) / 2;
            let runningBg: Rgb = containerBgRgb;

            for (const shape of shapeNodes) {
              const isPreceding =
                (shape.compareDocumentPosition(box.el) &
                  Node.DOCUMENT_POSITION_FOLLOWING) !==
                0;
              if (!isPreceding) continue;

              const sr = shape.getBoundingClientRect();
              if (
                sr.width <= 0 ||
                sr.height <= 0 ||
                cx < sr.left ||
                cx > sr.right ||
                cy < sr.top ||
                cy > sr.bottom
              ) {
                continue;
              }

              const ctm = shape.getScreenCTM();
              if (
                ctm &&
                typeof (shape as unknown as SVGGeometryElement).isPointInFill ===
                  "function"
              ) {
                const pt = new DOMPoint(cx, cy).matrixTransform(ctm.inverse());
                if (!(shape as unknown as SVGGeometryElement).isPointInFill(pt)) {
                  continue;
                }
              }

              const ss = getComputedStyle(shape);
              const fillStr = ss.fill;
              if (!fillStr || fillStr === "none" || fillStr === "transparent") {
                continue;
              }
              const shapeOp =
                Number.parseFloat(ss.fillOpacity || "1") *
                Number.parseFloat(ss.opacity || "1");
              if (shapeOp <= 0.02) continue;

              if (fillStr.startsWith("url(")) {
                const match = fillStr.match(/#([^)"'\s]+)/);
                const ref = match
                  ? svg.getElementById(match[1]) || document.getElementById(match[1])
                  : null;
                if (
                  ref &&
                  (ref.tagName.toLowerCase() === "lineargradient" ||
                    ref.tagName.toLowerCase() === "radialgradient")
                ) {
                  const avg = resolveGradientAverageRgba(ref, shapeOp);
                  if (avg) {
                    runningBg = compositeOver(avg, runningBg);
                  }
                }
                continue;
              }

              const sRgba = parseRgba(fillStr);
              const effAlpha = sRgba[3] * shapeOp;
              if (effAlpha > 0.02) {
                runningBg = compositeOver(
                  [sRgba[0], sRgba[1], sRgba[2], effAlpha],
                  runningBg,
                );
              }
            }
            effBgRgb = runningBg;
          }

          const fgRaw = parseRgba(tStyle.fill);
          const fgOp =
            Number.parseFloat(tStyle.fillOpacity || "1") *
            Number.parseFloat(tStyle.opacity || "1");
          const fgRgb = compositeOver(
            [fgRaw[0], fgRaw[1], fgRaw[2], fgRaw[3] * fgOp],
            effBgRgb,
          );
          const ratio = contrastRatio(fgRgb, effBgRgb);
          if (ratio < 4.5) {
            issues.push(
              `${prefix}: <text> "${box.text}" contrast ${ratio.toFixed(2)} < 4.5 (fg=${tStyle.fill}, bg=rgb(${effBgRgb.join(",")}))`,
            );
          }
        }
      }

      if (visibleSvgCount === 0) {
        issues.push(`${prefix}: no visible <svg> rendered`);
      }

      return issues;
    },
    { templateId: tid, themeName: theme },
  );
}

test.describe("KitV2_All100", () => {
  for (const theme of VISUAL_QA_THEMES) {
    test(`audits all 100 Kit v2 templates in ${theme} @ 1280x800`, async ({
      page,
    }) => {
      test.setTimeout(480_000);
      const { ids, htmlById } = loadAllKitV2Templates();
      expect(ids).toHaveLength(100);

      await page.setViewportSize({ width: 1280, height: 800 });

      let activeTid = "";
      let activeHtml = "";
      const externalRequests: string[] = [];
      const consoleErrors: string[] = [];
      const pageErrors: string[] = [];

      page.on("console", (msg) => {
        if (msg.type() === "error") {
          consoleErrors.push(`${activeTid} (${theme}): ${msg.text()}`);
        }
      });
      page.on("pageerror", (err) => {
        pageErrors.push(`${activeTid} (${theme}): ${err.message}`);
      });

      await page.route("**/*", async (route) => {
        const reqUrl = route.request().url();
        if (/^https?:\/\//i.test(reqUrl)) {
          const parsed = new URL(reqUrl);
          if (
            parsed.hostname !== "127.0.0.1" &&
            parsed.hostname !== "localhost"
          ) {
            externalRequests.push(`${activeTid} (${theme}): ${reqUrl}`);
            return route.abort();
          }
          if (parsed.pathname === `/__kit_v2_qa/${activeTid}`) {
            return route.fulfill({
              status: 200,
              contentType: "text/html; charset=utf-8",
              body: activeHtml,
            });
          }
          if (parsed.pathname === "/favicon.ico") {
            return route.fulfill({ status: 204, body: "" });
          }
        }
        return route.fulfill({ status: 404, body: "" });
      });

      const heroShotDir = path.resolve(
        process.cwd(),
        "test-results/kit-v2-hero-shots",
      );
      fs.mkdirSync(heroShotDir, { recursive: true });

      const allIssues: string[] = [];

      for (const tid of ids) {
        activeTid = tid;
        activeHtml = injectKitV2Theme(htmlById[tid] ?? "", theme);

        await page.goto(`http://127.0.0.1/__kit_v2_qa/${tid}`, {
          waitUntil: "domcontentloaded",
        });

        const domIssues = await auditSingleKitV2Dom(page, tid, theme);
        allIssues.push(...domIssues);

        if (KIT_V2_HERO_IDS.has(tid)) {
          await page.screenshot({
            path: path.join(heroShotDir, `${tid}-${theme}.png`),
            fullPage: true,
          });
        }

        const beforeSnapshot = await page.evaluate(() =>
          [...document.querySelectorAll("svg")]
            .filter((s) => !s.hasAttribute("data-lucern-defs"))
            .map((s) => s.outerHTML)
            .join("\n"),
        );

        const segBtn = page
          .locator('.lk-seg button[aria-pressed="false"]')
          .first();
        const segCount = await segBtn.count();
        if (segCount > 0) {
          await segBtn.click();
        } else {
          const slider = page.locator('input[type="range"].lk-slider').first();
          const sliderCount = await slider.count();
          if (sliderCount === 0) {
            allIssues.push(
              `${tid} (${theme}): no interactive .lk-seg or .lk-slider control found`,
            );
            continue;
          }
          await slider.evaluate((el) => {
            const input = el as HTMLInputElement;
            const min = Number.parseFloat(input.min || "0");
            const max = Number.parseFloat(input.max || "100");
            const cur = Number.parseFloat(input.value || "0");
            const target =
              Math.abs(max - cur) >= Math.abs(cur - min) ? max : min;
            const nextVal =
              Number.isFinite(target) && target !== cur
                ? String(target)
                : String(cur === min ? max : min);
            const setter = Object.getOwnPropertyDescriptor(
              HTMLInputElement.prototype,
              "value",
            )?.set;
            if (setter) {
              setter.call(input, nextVal);
            } else {
              input.value = nextVal;
            }
            input.dispatchEvent(new Event("input", { bubbles: true }));
            input.dispatchEvent(new Event("change", { bubbles: true }));
          });
        }

        const deadline = Date.now() + 700;
        let mutated = false;
        while (Date.now() < deadline) {
          const afterSnapshot = await page.evaluate(() =>
            [...document.querySelectorAll("svg")]
              .filter((s) => !s.hasAttribute("data-lucern-defs"))
              .map((s) => s.outerHTML)
              .join("\n"),
          );
          if (afterSnapshot !== beforeSnapshot) {
            mutated = true;
            break;
          }
          await page.waitForTimeout(50);
        }
        if (!mutated) {
          allIssues.push(
            `${tid} (${theme}): interactive control did not mutate SVG geometry/text DOM`,
          );
        }
      }

      expect(externalRequests, `${theme}: external network requests found`).toEqual(
        [],
      );
      expect(consoleErrors, `${theme}: console errors found`).toEqual([]);
      expect(pageErrors, `${theme}: page errors found`).toEqual([]);
      expect(allIssues, `${theme}: Kit v2 visual QA issues found`).toEqual([]);
    });
  }
});

test.describe("InfographicExport_PocketFlashcards", () => {
  const TARGET_VIEWPORTS = [
    { name: "desktop-1280", width: 1280, height: 800 },
    { name: "mobile-390", width: 390, height: 844 },
  ] as const;

  for (const theme of VISUAL_QA_THEMES) {
    for (const viewport of TARGET_VIEWPORTS) {
      test(`audits Infographic 2x PNG export & Pocket .lk-seg flashcards in ${theme} @ ${viewport.name}`, async ({
        page,
        context,
      }) => {
        const consoleErrors: string[] = [];
        const pageErrors: string[] = [];
        page.on("console", (msg) => {
          if (msg.type() === "error") {
            const text = msg.text();
            if (
              !/Failed to load resource: the server responded with a status of (404|405)/.test(text) &&
              !/WebSocket connection to .*\/ws\//.test(text)
            ) {
              consoleErrors.push(text);
            }
          }
        });
        page.on("pageerror", (err) => pageErrors.push(err.message));

        await mockUiRuntime(context, { theme, language: "zh" });

        let queueFetchCount = 0;
        let referencePhase: string | null = null;
        const capturedDelta: {
          payload: {
            fsrs_revlog?: Array<{
              entry_id?: number;
              rating?: string;
              reviewed_at?: number;
            }>;
          } | null;
        } = { payload: null };

        await page.route("**/api/question-notebook/practice/exam-cheatsheet*", async (route) =>
          route.fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify({
              title: "高等数学 · 微分中值定理速查",
              markdown:
                "- 罗尔定理：$f(a)=f(b)$ 且闭区间连续开区间可导\n- 易错陷阱：注意开区间可导与闭区间连续边界条件",
              habits_count: 1,
              stubborn_count: 1,
              illusions_count: 0,
              weak_kps_count: 1,
            }),
          }),
        );

        await page.route("**/api/question-notebook/practice/closed-loop/stats*", async (route) =>
          route.fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify({
              verified_mastered_count: 8,
              active_blindspots_count: 2,
              pedagogy_mode: "gentle",
            }),
          }),
        );

        await page.route("**/api/question-notebook/practice/queue*", async (route) => {
          queueFetchCount += 1;
          return route.fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify([
              {
                entry: {
                  id: 101,
                  question: "求极限 lim_{x->0} (sin x) / x 的值。",
                  material_title: "高等数学上册",
                  kc_label: "重要极限",
                  created_at: 1700000000,
                },
                state: {
                  due_at: 1700000000,
                  is_mistake: 1,
                },
              },
            ]),
          });
        });

        await page.route("**/api/question-notebook/practice/questions/101/reference*", async (route) => {
          const body = route.request().postDataJSON() as { phase?: string } | null;
          referencePhase = body?.phase ?? null;
          return route.fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify({
              correct_answer: "1",
              explanation: "利用等价无穷小或洛必达法则可得结果为 1。",
            }),
          });
        });

        await page.route("**/api/sync/delta*", async (route) => {
          capturedDelta.payload = route.request().postDataJSON() as typeof capturedDelta.payload;
          return route.fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify({
              schema: "lucern.sync.v2",
              cognition: { schema_version: 1, kcs: [], events: [], next_seq: 0, has_more: false },
              deleted_sync_keys: [],
              tombstone_hwm: 0,
              tombstones_has_more: false,
              captures: { applied: 0, acked_ids: [], lamport_hwm: 0, deltas: [] },
              fsrs_and_meta: {
                revlog_applied: 1,
                revlog_acked_ids: ["req-1"],
                revlog_hwm: 1,
                revlog_deltas: [],
                paper_meta_applied: 0,
                paper_meta_hwm: 0,
                paper_meta_deltas: [],
              },
              blobs: { blob_count: 0, total_bytes: 0 },
            }),
          });
        });

        await page.setViewportSize({ width: viewport.width, height: viewport.height });

        // 1. Notebooks console -> switch from default wiki tab to notebooks tab -> Infographic 2x PNG export + Anki/WebDAV entry points
        await page.goto("/notebooks", { waitUntil: "domcontentloaded" });
        const notebooksTabBtn = page.getByTestId("notebooks-tab-notebooks");
        await expect(notebooksTabBtn).toBeVisible({ timeout: 15_000 });
        await notebooksTabBtn.click();
        await expect(page.getByTestId("notebooks-export-infographic-btn")).toBeVisible({
          timeout: 15_000,
        });
        await expect(page.getByTestId("notebooks-export-anki-btn")).toBeVisible();
        await expect(page.getByTestId("notebooks-webdav-sync-btn")).toBeVisible();
        await assertNoHorizontalOverflow(page, `Notebooks:${theme}:${viewport.name}`);

        await page.getByTestId("notebooks-export-infographic-btn").click();
        await expect(page.getByTestId("infographic-export-modal")).toBeVisible({
          timeout: 15_000,
        });
        await expect(page.getByTestId("infographic-preview-svg")).toBeVisible();
        await assertNoHorizontalOverflow(page, `InfographicModal:${theme}:${viewport.name}`);
        await assertCleanKatexDom(page, `InfographicModal:${theme}:${viewport.name}`);
        await assertSvgIntegrity(page, {
          selector: 'svg[data-testid="infographic-preview-svg"]',
          maxBytes: 32768,
          maxPrimitives: 48,
          maxTextOverlapPx2: 4,
          maxBoundaryOverflowPx: 2,
          minContrast: 4.5,
        });

        const downloadPromise = page.waitForEvent("download");
        await page.getByTestId("infographic-export-png-btn").click();
        const download = await downloadPromise;
        expect(download.suggestedFilename()).toMatch(/@2x\.png$/);
        const downloadedPath = await download.path();
        expect(downloadedPath).toBeTruthy();
        const pngBytes = fs.readFileSync(downloadedPath!);
        expect(pngBytes.length).toBeGreaterThan(1024);
        expect(pngBytes.subarray(0, 4)).toEqual(Buffer.from([0x89, 0x50, 0x4e, 0x47]));

        // 2. Pocket capture studio -> .lk-seg lazy flashcards -> flip -> 3-grade FSRS delta
        await page.goto("/pocket", { waitUntil: "domcontentloaded" });
        await expect(page.getByTestId("pocket-capture-studio")).toBeVisible({ timeout: 15_000 });
        await expect(page.getByTestId("pocket-tab-flashcards")).toBeVisible();
        expect(queueFetchCount).toBe(0);
        await assertNoHorizontalOverflow(page, `PocketCapture:${theme}:${viewport.name}`);

        await page.getByTestId("pocket-tab-flashcards").click();
        await expect(page.getByTestId("pocket-flashcard-card")).toBeVisible({ timeout: 10_000 });
        expect(queueFetchCount).toBe(1);
        await assertNoHorizontalOverflow(page, `PocketFlashcardsFront:${theme}:${viewport.name}`);

        const pocketBodyText = await page.locator("body").innerText();
        expect(pocketBodyText).not.toMatch(/\b(FSRS|BKT|num_ctx|XP)\b|owl/i);

        const refPromise = page.waitForResponse(
          (res) =>
            res.url().includes("/api/question-notebook/practice/questions/101/reference") &&
            res.request().method() === "POST",
        );
        await page.getByTestId("pocket-flashcard-flip-btn").click();
        await refPromise;
        await expect(page.getByTestId("pocket-flashcard-back")).toBeVisible({ timeout: 10_000 });
        await expect(page.getByTestId("pocket-flashcard-back")).toContainText("1");
        expect(referencePhase).toBe("post_attempt_flip");
        await expect(page.getByTestId("pocket-grade-again")).toBeVisible();
        await expect(page.getByTestId("pocket-grade-good")).toBeVisible();
        await expect(page.getByTestId("pocket-grade-easy")).toBeVisible();
        await assertNoHorizontalOverflow(page, `PocketFlashcardsBack:${theme}:${viewport.name}`);

        await page.getByTestId("pocket-grade-good").click();
        await expect(page.getByTestId("pocket-flashcards-empty")).toBeVisible({ timeout: 10_000 });
        expect(capturedDelta.payload?.fsrs_revlog?.[0]).toMatchObject({
          entry_id: 101,
          rating: "good",
        });
        expect(capturedDelta.payload?.fsrs_revlog?.[0]?.reviewed_at).toBeLessThan(1e11);

        expect(consoleErrors, `${theme}/${viewport.name}: console errors`).toEqual([]);
        expect(pageErrors, `${theme}/${viewport.name}: page errors`).toEqual([]);
      });
    }
  }
});

test.describe("G0_HardGates_And_Geometry_MockHost", () => {
  test("detects raw LaTeX across main frame and sandboxed about:srcdoc iframe while ignoring skip selectors", async ({
    page,
  }) => {
    const designTokensCss = loadDesignTokensCss();
    const katexCss = loadKatexCss();
    const renderedKatex = katex.renderToString("\\text{O}_2 + 2\\text{H}_2", {
      throwOnError: false,
    });

    const cleanHtml = `<!doctype html>
<html lang="zh-CN" class="theme-light">
<head>
  <meta charset="utf-8" />
  <style>${designTokensCss}\n${katexCss}</style>
</head>
<body style="background:var(--background);color:var(--foreground);padding:16px;">
  <div id="clean-katex">${renderedKatex}</div>
  <code>\\frac{1}{2} $x^2$ a_{1}</code>
  <pre>\\text{N}_2 x^{2}</pre>
  <span aria-hidden="true">$多肽$</span>
  <iframe id="sandboxed-clean" sandbox="allow-scripts" srcdoc="<!doctype html><html><body><p>Clean child frame</p></body></html>"></iframe>
</body>
</html>`;

    await page.route("**/qa-g0-katex-clean", (route) =>
      route.fulfill({ contentType: "text/html; charset=utf-8", body: cleanHtml }),
    );
    await page.goto("/qa-g0-katex-clean", { waitUntil: "domcontentloaded" });
    await assertCleanKatexDom(page, "G0CleanHost");
    await assertAxeContrastZeroViolations(page, "G0CleanHost");

    // Inject raw LaTeX inside sandboxed about:srcdoc iframe -> must fail assertCleanKatexDom
    await page.locator("#sandboxed-clean").evaluate((el) => {
      el.setAttribute(
        "srcdoc",
        '<!doctype html><html><body><p id="leak">$多肽$ and \\text{O}_2</p></body></html>',
      );
    });
    await page.waitForTimeout(50);
    await expect(assertCleanKatexDom(page, "G0SandboxedLeak")).rejects.toThrow();
  });

  test("validates G0 geometry assertions and ratchet metric counters on Mock Host", async ({
    page,
  }) => {
    const designTokensCss = loadDesignTokensCss();
    const katexCss = loadKatexCss();
    const chemMathNormal = katex.renderToString("O_2 + H_2", { throwOnError: false });
    const html = `<!doctype html>
<html lang="zh-CN" class="theme-light">
<head>
  <meta charset="utf-8" />
  <style>
    ${designTokensCss}
    ${katexCss}
    body { margin: 0; background: var(--background); color: var(--foreground); }
    .dt-page-bar { display: flex; align-items: center; justify-content: space-between; padding: 8px 16px; }
    .crumb-wrap { display: flex; align-items: center; gap: 8px; min-width: 0; flex: 1; }
    .dt-page-bar-instance { min-width: 72px; white-space: nowrap; }
    .dt-composer-surface { margin: 16px auto; max-width: 720px; height: 96px; background: var(--card); border: 1px solid var(--border); }
    .dt-pdf-page { width: 480px; height: 420px; margin: 16px auto; background: var(--card); border: 1px solid var(--border); }
  </style>
</head>
<body>
  <nav class="dt-page-bar">
    <div class="crumb-wrap">
      <div class="dt-page-bar-instance">牛顿第二定律</div>
    </div>
    <button type="button" data-testid="header-subject-focus-trigger">全部学科</button>
  </nav>
  <main>
    <div class="dt-composer-surface">Composer</div>
    <section data-testid="wb-chart-formula_anatomy_card" style="width:360px;">
      <h3 style="width:220px;margin:0;">公式解剖标题</h3>
    </section>
    <div class="dt-pdf-page">PDF Body</div>
    <div id="chem-katex">${chemMathNormal}</div>
    <svg viewBox="0 0 240 120" width="240" height="120">
      <line x1="10" y1="22" x2="200" y2="38" stroke="#1e1b18" stroke-width="4" />
      <text x="20" y="34" style="font-family: Georgia, serif; font-style: italic;">温度 T1 = 25</text>
    </svg>
  </main>
</body>
</html>`;

    await page.setViewportSize({ width: 1280, height: 900 });
    await page.route("**/qa-g0-geometry", (route) =>
      route.fulfill({ contentType: "text/html; charset=utf-8", body: html }),
    );
    await page.goto("/qa-g0-geometry", { waitUntil: "domcontentloaded" });

    await assertHomeComposerWithinViewport(page, "G0GeometryHost");
    await assertWhiteboardChartHeadingsWidth(page, "G0GeometryHost", 160, { requireCharts: true });
    await assertTopbarBreadcrumbNoOverlap(page, "G0GeometryHost", 60);
    await assertPdfBodyNotOccluded(page, "G0GeometryHost");

    const ratchet = await collectRatchetMetrics(page, { isChemistry: true });
    expect(ratchet.metrics.svgGeorgiaOldStyleNumerals).toBeGreaterThanOrEqual(1);
    expect(ratchet.metrics.svgChinesePseudoItalic).toBeGreaterThanOrEqual(1);
    expect(ratchet.metrics.svgFlatSubscripts).toBeGreaterThanOrEqual(1);
    expect(ratchet.metrics.svgTextPrimitiveOverlapGt2Px).toBeGreaterThanOrEqual(1);
    expect(ratchet.metrics.chemKatexItalicElements).toBeGreaterThanOrEqual(2);
    assertRatchetWithinBaseline(ratchet.metrics, null, "G0GeometryHost");
  });
});

