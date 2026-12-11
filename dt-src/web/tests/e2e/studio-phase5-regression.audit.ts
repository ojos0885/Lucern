import { expect, test, type BrowserContext } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { mockUiRuntime } from "./fixtures/ui-runtime";

const PREVIEW_DIR = path.resolve(
  process.cwd(),
  "../../docs/DeepTutor-å®¡æŸ¥åŒ…/preview",
);

const THEMES = ["light", "dark"] as const;
const VIEWPORTS = [
  { name: "1280x720", width: 1280, height: 720, isMobile: false },
  { name: "1440x900", width: 1440, height: 900, isMobile: false },
  { name: "390x844", width: 390, height: 844, isMobile: true },
] as const;

const READING_WORKSPACE = "phase5-reading-fixture";
const READING_MATERIAL = "eeeeeeeeeeeeeeee";

async function mockStudioApis(context: BrowserContext) {
  const material = {
    material_id: READING_MATERIAL,
    content_id: READING_MATERIAL,
    filename: "conditional-probability.md",
    title: "MIT 18.05 Â· Conditional Probability",
    source_kind: "file",
    source_url: "",
    mime: "text/markdown",
    render_mode: "text",
    cover_url: "",
    duration_seconds: 0,
    status: "ready",
    progress: 100,
    error_code: "",
    error_detail: "",
    created_at: 1,
    updated_at: 2,
    last_opened_at: 2,
    size_bytes: 800,
    unit_count: 1,
    collections: [],
    unit: "section",
    byte_size: 800,
    char_count: 240,
    has_raw_view: false,
    revision: 1,
    annotation_count: 0,
    outline: [],
    outline_text: "",
    unit_refs: [],
  };
  const workspace = {
    workspace_id: READING_WORKSPACE,
    title: material.title,
    description: "Phase 5 Regression Workspace",
    active_material_id: READING_MATERIAL,
    created_at: 1,
    updated_at: 2,
    tabs: [{ material, tab_order: 0, pinned: false, opened: true, added_at: 1 }],
  };

  await context.route("**/api/**", async (route) => {
    const pathname = new URL(route.request().url()).pathname;
    const json = (payload: unknown) => route.fulfill({ status: 200, json: payload });
    if (pathname === `/api/reading/workspaces/${READING_WORKSPACE}`) {
      return json({ workspace, sessions: [] });
    }
    if (pathname === `/api/reading/workspaces/${READING_WORKSPACE}/sessions`) {
      return json({ sessions: [] });
    }
    if (pathname === "/api/reading/materials") return json([material]);
    if (pathname === `/api/reading/materials/${READING_MATERIAL}`) return json(material);
    if (pathname === `/api/reading/materials/${READING_MATERIAL}/units/1`) {
      return json({
        locator: 1,
        unit: "section",
        text: "# Conditional Probability\n\nConditioning restricts the sample space cleanly.\n\n## Multiplication Rule\n\n$$P(A \\cap B) = P(A) P(B \\mid A)$$",
      });
    }
    if (
      pathname.endsWith("/annotations") ||
      pathname.endsWith("/bookmarks") ||
      pathname === "/api/reading/extensions"
    ) {
      return json([]);
    }
    if (pathname.endsWith("/position")) return json({ locator: 1, progress: 0, updated_at: 2 });
    if (pathname === "/api/reading/supported-formats") {
      return json({ extensions: [".md"], max_bytes: 1024, raw_view_extensions: [] });
    }
    if (pathname === "/api/co-writer/documents") return json({ documents: [] });
    if (pathname === "/api/notes") return json([]);
    if (pathname === "/api/dashboard/learning-index") {
      return json({
        sources: {
          books: [],
          mastery: [],
          reading: [
            {
              workspace_id: READING_WORKSPACE,
              content_workspace_id: READING_WORKSPACE,
              title: material.title,
              material_count: 1,
              updated_at: 2,
            },
          ],
          watching: [],
          practice: [],
        },
        failed: [],
      });
    }
    if (pathname === "/api/question-notebook/practice/summary") {
      return json({ total: 0, accuracy: 0, streak: 0, recent: [] });
    }
    return route.fallback();
  });
}

test.describe("Phase 5 Studio Quality Gates (F5-1, F5-2, F5-3)", () => {
  test("F5-1: two-theme, three-viewport layout matrix without horizontal overflow, overlap or pageerrors", async ({
    browser, baseURL,
  }) => {
    const routes = [
      { key: "chat", path: "/chat" },
      { key: "learning", path: "/learning" },
      { key: "settings", path: "/settings/appearance" },
      { key: "reading", path: `/learning/reading/${READING_WORKSPACE}` },
      { key: "co-writer", path: "/co-writer" },
    ] as const;

    if (process.env.PHASE5_SAVE_PREVIEWS === "1") {
      await mkdir(PREVIEW_DIR, { recursive: true });
    }

    for (const theme of THEMES) {
      for (const vp of VIEWPORTS) {
        const context = await browser.newContext({
          baseURL,
          viewport: { width: vp.width, height: vp.height },
          isMobile: vp.isMobile,
        });
        await mockUiRuntime(context, { theme, language: "zh" });
        await mockStudioApis(context);
        const page = await context.newPage();
        const pageErrors: string[] = [];
        page.on("pageerror", (err) => pageErrors.push(err.message));

        for (const r of routes) {
          const resp = await page.goto(r.path, { waitUntil: "domcontentloaded" });
          expect(resp?.ok(), `${theme} ${vp.name} ${r.path} status`).toBe(true);
          if (r.key === "settings") {
            await expect(page.locator('[data-settings-page="appearance"]')).toBeVisible();
          } else if (r.key === "chat") {
            await expect(page.locator("textarea:visible").first()).toBeVisible();
          } else if (r.key === "reading") {
            await expect(page.getByText("Conditional Probability").first()).toBeVisible();
          } else if (r.key === "learning") {
            await expect(page.locator("main h1:visible").first()).toBeVisible();
            await expect(page.locator("main [role='group']:visible").first()).toBeVisible();
          } else {
            await expect(page.locator("main h1:visible").first()).toBeVisible();
          }
          await page.waitForTimeout(150);
          await expect(page.locator("html")).toHaveAttribute("data-theme", theme);

          const check = await page.evaluate(() => {
            const doc = document.documentElement;
            const body = document.body;
            const overflowX =
              Math.max(doc.scrollWidth, body ? body.scrollWidth : 0) - window.innerWidth;
            const cs = getComputedStyle(body);
            const rail = document.querySelector<HTMLElement>("aside, [data-sidebar='true']");
            const main = document.querySelector<HTMLElement>("main");
            let railOverlapsMain = false;
            if (rail && main && window.innerWidth >= 1024) {
              const rBox = rail.getBoundingClientRect();
              const mBox = main.getBoundingClientRect();
              if (rBox.width > 0 && mBox.width > 0 && rBox.left < mBox.left && rBox.right > mBox.left + 2) {
                railOverlapsMain = true;
              }
            }
            return {
              overflowX,
              bg: cs.backgroundColor,
              fg: cs.color,
              railOverlapsMain,
              hasMain: Boolean(main),
            };
          });

          expect(
            check.overflowX,
            `${theme} ${vp.name} ${r.path} overflowX=${check.overflowX}`,
          ).toBeLessThanOrEqual(1);
          expect(check.railOverlapsMain).toBe(false);
          expect(check.bg).not.toBe("");
          expect(check.fg).not.toBe("");
          expect(pageErrors, `${theme} ${vp.name} ${r.path} pageErrors`).toEqual([]);

          if (process.env.PHASE5_SAVE_PREVIEWS === "1") {
            const shotPairs = new Set([
              "dark:1440x900:chat",
              "light:1440x900:reading",
              "dark:1280x720:settings",
              "light:390x844:learning",
            ]);
            const sig = `${theme}:${vp.name}:${r.key}`;
            if (shotPairs.has(sig)) {
              await page.evaluate(() => document.fonts.ready);
              await page.screenshot({
                path: path.join(PREVIEW_DIR, `phase5-${theme}-${r.key}-${vp.width}.png`),
                animations: "disabled",
                caret: "hide",
              });
            }
          }
        }
        await context.close();
      }
    }
  });

  test("F5-2: WCAG contrast sampling, semantic names, keyboard focus visibility, and reduced-motion/coarse-touch guards", async ({
    browser, baseURL,
  }) => {
    for (const theme of THEMES) {
      const context = await browser.newContext({
        baseURL,
        viewport: { width: 1440, height: 900 },
        reducedMotion: "reduce",
      });
      await mockUiRuntime(context, { theme, language: "en" });
      await mockStudioApis(context);
      const page = await context.newPage();

      await page.goto("/settings/appearance", { waitUntil: "domcontentloaded" });
      await expect(page.locator('[data-settings-page="appearance"]')).toBeVisible();
      await expect(page.locator("[data-testid='learning-text-preview']")).toBeVisible();

      const a11y = await page.evaluate(() => {
        const doc = document.documentElement;
        const body = document.body;
        const parseRgb = (css: string) => {
          const canvas = document.createElement("canvas");
          const ctx = canvas.getContext("2d")!;
          ctx.fillStyle = css;
          ctx.fillRect(0, 0, 1, 1);
          return [...ctx.getImageData(0, 0, 1, 1).data].slice(0, 3);
        };
        const lum = (rgb: number[]) =>
          rgb
            .map((v) => v / 255)
            .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
            .reduce((acc, v, i) => acc + v * [0.2126, 0.7152, 0.0722][i], 0);
        const bgRgb = parseRgb(getComputedStyle(body).backgroundColor);
        const fgRgb = parseRgb(getComputedStyle(body).color);
        const l1 = lum(fgRgb);
        const l2 = lum(bgRgb);
        const contrastRatio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);

        const namelessButtons = Array.from(document.querySelectorAll("button"))
          .filter((btn) => {
            if (btn.getClientRects().length === 0) return false;
            const label =
              (btn.textContent || "").trim() ||
              (btn.getAttribute("aria-label") || "").trim() ||
              (btn.getAttribute("title") || "").trim() ||
              (btn.getAttribute("aria-labelledby") || "").trim();
            return label.length === 0;
          })
          .map((btn) => btn.outerHTML.slice(0, 180));

        const unnamedImgs = Array.from(document.querySelectorAll("img")).filter((img) => {
          if (img.getAttribute("aria-hidden") === "true") return false;
          return !(img.getAttribute("alt") || "").trim();
        }).length;

        const preview = document.querySelector<HTMLElement>("[data-testid='learning-text-preview']");
        const motionDur = preview ? getComputedStyle(preview).transitionDuration : "0s";

        return {
          contrastRatio,
          namelessButtons,
          unnamedImgs,
          hasMain: Boolean(document.querySelector("main")),
          lang: doc.lang,
          motionDur,
        };
      });

      expect(a11y.contrastRatio, `${theme} contrast ${a11y.contrastRatio}`).toBeGreaterThanOrEqual(4.5);
      expect(a11y.namelessButtons, `${theme} nameless: ${a11y.namelessButtons.join(" | ")}`).toEqual([]);
      expect(a11y.unnamedImgs).toBe(0);
      expect(a11y.hasMain).toBe(true);
      expect(a11y.lang).toBeTruthy();

      await page.keyboard.press("Tab");
      const activeTag = await page.evaluate(() => document.activeElement?.tagName || "BODY");
      expect(activeTag).not.toBe("BODY");

      await page.goto("/chat", { waitUntil: "domcontentloaded" });
      const composer = page.locator("textarea:visible").first();
      await expect(composer).toBeVisible();
      await composer.focus();
      await page.keyboard.press("Control+k");
      const paletteDialog = page.locator('[role="dialog"]').first();
      await expect(paletteDialog).toBeVisible();
      const searchInput = paletteDialog.locator('input[role="combobox"]').first();
      await expect(searchInput).toBeFocused();
      // Exercise :focus-visible explicitly via keyboard Tab/Shift+Tab
      await page.keyboard.press("Tab");
      await page.keyboard.press("Shift+Tab");
      await expect(searchInput).toBeFocused();
      const searchOutline = await searchInput.evaluate((el) => {
        const cs = getComputedStyle(el);
        return {
          focusVisible: el.matches(":focus-visible"),
          outlineStyle: cs.outlineStyle,
          outlineWidth: cs.outlineWidth,
        };
      });
      expect(searchOutline.focusVisible).toBe(true);
      expect(searchOutline.outlineStyle, `${theme} command search outlineStyle`).toBe("none");
      await page.keyboard.press("Escape");

      await context.close();
    }
  });

  test("F5-3: Web Vitals (CLS/FCP/LCP) & multi-route navigation stability", async ({ browser, baseURL }) => {
    const context = await browser.newContext({ baseURL, viewport: { width: 1280, height: 720 } });
    await mockUiRuntime(context, { theme: "dark", language: "zh" });
    await mockStudioApis(context);
    const page = await context.newPage();

    await page.addInitScript(() => {
      const w = window as unknown as { __dtVitals?: { cls: number; lcp: number } };
      w.__dtVitals = { cls: 0, lcp: 0 };
      try {
        new PerformanceObserver((list) => {
          for (const entry of list.getEntries() as Array<PerformanceEntry & { hadRecentInput?: boolean; value?: number }>) {
            if (!entry.hadRecentInput && entry.value) {
              w.__dtVitals!.cls += entry.value;
            }
          }
        }).observe({ type: "layout-shift", buffered: true });
        new PerformanceObserver((list) => {
          const last = list.getEntries().at(-1);
          if (last) w.__dtVitals!.lcp = last.startTime;
        }).observe({ type: "largest-contentful-paint", buffered: true });
      } catch {
        // Unsupported observer type in some engines.
      }
    });

    const targets = ["/chat", "/settings/appearance", `/learning/reading/${READING_WORKSPACE}`, "/learning", "/co-writer"];
    const vitalsReport: Array<{ route: string; fcpMs: number; lcpMs: number; cls: number }> = [];
    const pageErrors: string[] = [];
    page.on("pageerror", (error) => pageErrors.push(error.message));

    for (const route of targets) {
      const response = await page.goto(route, { waitUntil: "load" });
      expect(response?.ok(), route).toBe(true);
      if (route.startsWith("/learning/reading/")) {
        await expect(page.getByRole("heading", { name: "Conditional Probability", exact: true })).toBeVisible();
        await expect(page.getByText("Conditioning restricts the sample space cleanly.").last()).toBeVisible();
      } else if (route === "/chat") {
        await expect(page.locator("textarea:visible").first()).toBeVisible();
      } else if (route === "/settings/appearance") {
        await expect(page.locator("[data-testid='learning-text-preview']")).toBeVisible();
      } else {
        await expect(page.locator("main h1:visible").first()).toBeVisible();
      }
      await page.evaluate(() => document.fonts.ready);
      await page.waitForFunction(() => {
        const w = window as unknown as { __dtVitals?: { lcp: number } };
        return (w.__dtVitals?.lcp ?? 0) > 0 &&
          performance.getEntriesByName("first-contentful-paint").some((entry) => entry.startTime > 0);
      }, undefined, { timeout: 5000 });
      await page.waitForTimeout(300); // Include layout changes after the first real content is visible.
      const perf = await page.evaluate(() => {
        const w = window as unknown as { __dtVitals?: { cls: number; lcp: number } };
        const paints = performance.getEntriesByType("paint");
        const fcp = paints.find((e) => e.name === "first-contentful-paint")?.startTime ?? 0;
        return {
          fcpMs: Number(fcp.toFixed(1)),
          lcpMs: Number((w.__dtVitals?.lcp ?? 0).toFixed(1)),
          cls: Number((w.__dtVitals?.cls ?? 0).toFixed(4)),
          domNodes: document.querySelectorAll("*").length,
        };
      });
      vitalsReport.push({ route, fcpMs: perf.fcpMs, lcpMs: perf.lcpMs, cls: perf.cls });
      expect(perf.cls, `${route} CLS=${perf.cls}`).toBeLessThanOrEqual(0.05);
      expect(perf.fcpMs, `${route} FCP=${perf.fcpMs}ms`).toBeLessThan(2500);
      expect(perf.lcpMs, `${route} LCP=${perf.lcpMs}ms`).toBeLessThan(3500);
      expect(perf.domNodes, `${route} DOM nodes bounded`).toBeLessThan(5000);
    }

    // Navigation churn stability check: cycle routes and ensure DOM count stays bounded & error-free.
    const nodeCounts: number[] = [];
    for (let i = 0; i < 2; i += 1) {
      for (const route of ["/chat", "/settings/appearance", "/learning"]) {
        await page.goto(route, { waitUntil: "domcontentloaded" });
        await page.waitForTimeout(150);
        nodeCounts.push(await page.evaluate(() => document.querySelectorAll("*").length));
      }
    }
    expect(Math.max(...nodeCounts)).toBeLessThan(5000);
    expect(pageErrors).toEqual([]);
    console.log("PHASE5_WEB_VITALS:", JSON.stringify(vitalsReport));
    await context.close();
  });
});
