import fs from "node:fs";
import path from "node:path";
import { mkdir } from "node:fs/promises";
import { expect, test, type Locator, type Page } from "@playwright/test";

const SCREENSHOT_DIR =
  process.env.WAVE3_SCREENSHOT_DIR ||
  path.resolve(process.cwd(), "test-results", "wave3-screenshots");

const EVAL_PAPER_PATH =
  process.env.WAVE3_PAPER_PDF ||
  "D:\\Lucern-Eval-Corpus\\C_Academic_Papers\\C1_FlashAttention2_Dao2023_2307.08691.pdf";

async function saveShot(page: Page, filename: string) {
  await mkdir(SCREENSHOT_DIR, { recursive: true });
  await page.screenshot({
    path: path.join(SCREENSHOT_DIR, filename),
    animations: "disabled",
    caret: "hide",
  });
}

function attachNetworkAndConsoleGuards(page: Page) {
  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];
  const badResponses: string[] = [];
  const endpointHits = new Map<string, number>();
  const latenciesMs: number[] = [];
  const requestStart = new WeakMap<object, number>();

  page.on("console", (msg) => {
    if (msg.type() === "error") {
      consoleErrors.push(msg.text());
    }
  });
  page.on("pageerror", (err) => {
    pageErrors.push(err.message);
  });
  page.on("request", (req) => {
    requestStart.set(req, Date.now());
  });
  page.on("response", (res) => {
    const req = res.request();
    const url = res.url();
    const started = requestStart.get(req);
    if (started && url.includes("/api/")) {
      const pathname = new URL(url).pathname;
      if (
        !pathname.includes("/paper-five-c") &&
        !pathname.includes("/bilingual") &&
        !pathname.includes("/interrupt-qa")
      ) {
        latenciesMs.push(Date.now() - started);
      }
      endpointHits.set(pathname, (endpointHits.get(pathname) ?? 0) + 1);
    }
    if (res.status() >= 400 && url.includes("/api/")) {
      badResponses.push(`${res.status()} ${req.method()} ${url}`);
    }
  });

  return {
    assertClean(label: string) {
      expect(pageErrors, `${label}: uncaught page errors`).toEqual([]);
      expect(consoleErrors, `${label}: console.error logs`).toEqual([]);
      expect(badResponses, `${label}: HTTP 4xx/5xx responses`).toEqual([]);
      for (const [ep, count] of endpointHits.entries()) {
        expect(count, `${label}: excessive polling on ${ep}`).toBeLessThanOrEqual(40);
      }
    },
    p95LatencyMs() {
      if (!latenciesMs.length) return 0;
      const sorted = [...latenciesMs].sort((a, b) => a - b);
      const idx = Math.min(sorted.length - 1, Math.floor(sorted.length * 0.95));
      return sorted[idx];
    },
  };
}

async function assertThemeAndLayoutIntegrity(
  page: Page,
  theme: "light" | "dark",
  width: number,
  label: string,
) {
  await expect
    .poll(() =>
      page.evaluate(() => ({
        dataTheme: document.documentElement.getAttribute("data-theme"),
        hasDark: document.documentElement.classList.contains("dark"),
      })),
    )
    .toEqual({ dataTheme: theme, hasDark: theme === "dark" });

  const metrics = await page.evaluate(() => {
    const docWidth = document.documentElement.scrollWidth;
    const innerW = window.innerWidth;
    const bodyStyle = getComputedStyle(document.body);
    const nonCitationYellows: string[] = [];
    const all = document.querySelectorAll<HTMLElement>("body *");
    for (let i = 0; i < all.length; i += 1) {
      const el = all[i];
      if (el.getClientRects().length === 0) continue;
      if (
        el.closest(
          "mark, [data-citation], [data-annotation-highlight], [data-mark-color], [data-quote-highlight]",
        )
      ) {
        continue;
      }
      const st = getComputedStyle(el);
      if (
        st.backgroundColor === "rgb(255, 221, 0)" ||
        st.color === "rgb(255, 221, 0)" ||
        st.borderColor === "rgb(255, 221, 0)"
      ) {
        nonCitationYellows.push(`${el.tagName}.${el.className}`);
        if (nonCitationYellows.length >= 5) break;
      }
    }
    return {
      docWidth,
      innerW,
      fg: bodyStyle.color,
      bg: bodyStyle.backgroundColor,
      nonCitationYellows,
    };
  });

  expect(
    metrics.docWidth,
    `${label}: horizontal overflow at ${width}px (${metrics.docWidth} > ${metrics.innerW})`,
  ).toBeLessThanOrEqual(width + 1);
  expect(metrics.fg, `${label}: foreground equals background`).not.toEqual(metrics.bg);
  expect(metrics.nonCitationYellows, `${label}: #FFDD00 outside citation marks`).toEqual([]);
}

function solveJMathQuestionFromDom(promptText: string, optionTexts: string[]): number {
  const normalized = promptText.replace(/\s+/g, " ");
  // Pattern 1: number line point A at a, point B is d units to the right
  const m1 =
    normalized.match(/为\s*(-?\d+).*?距离为\s*(\d+).*右侧/) ||
    normalized.match(/at\s*(-?\d+).*?(\d+)\s*units to the right/i);
  if (m1) {
    const target = String(Number(m1[1]) + Number(m1[2]));
    const idx = optionTexts.findIndex((o) => o.replace(/[^0-9-]/g, "") === target);
    if (idx >= 0) return idx;
  }
  // Pattern 2: |x - c| with x = val
  const m2 =
    normalized.match(/x\s*=\s*(-?\d+).*?\|x\s*-\s*(\d+)\|/) ||
    normalized.match(/x\s*=\s*(-?\d+).*?x\s*-\s*(\d+)/);
  if (m2) {
    const target = String(Math.abs(Number(m2[1]) - Number(m2[2])));
    const idx = optionTexts.findIndex((o) => o.replace(/[^0-9-]/g, "") === target);
    if (idx >= 0) return idx;
  }
  // Pattern 3: (a^m)^n * a^p -> a^(m*n + p)
  const m3 = normalized.match(/a\^\{?(\d+)\}?.*?\)\^\{?(\d+)\}?.*?a\^\{?(\d+)\}?/);
  if (m3) {
    const exp = String(Number(m3[1]) * Number(m3[2]) + Number(m3[3]));
    const idx = optionTexts.findIndex((o) => o.includes(exp));
    if (idx >= 0) return idx;
  }
  // Pattern 4: (ax - b)^2 -> a^2 x^2 - 2ab x + b^2
  const m4 = normalized.match(/\((\d+)x\s*-\s*(\d+)\)\^2/);
  if (m4) {
    const a = Number(m4[1]);
    const b = Number(m4[2]);
    const mid = String(2 * a * b);
    const tail = String(b * b);
    const idx = optionTexts.findIndex(
      (o) => o.includes(`-${mid}`) && o.includes(`+${tail}`),
    );
    if (idx >= 0) return idx;
  }
  // Pattern 5: 2(ax + b) - (x + b) at x = val
  const m5 = normalized.match(/2\((\d+)x\s*\+\s*(\d+)\)\s*-\s*\(x\s*\+\s*\d+\).*?x\s*=\s*(-?\d+)/);
  if (m5) {
    const target = String((2 * Number(m5[1]) - 1) * Number(m5[3]) + Number(m5[2]));
    const idx = optionTexts.findIndex((o) => o.replace(/[^0-9-]/g, "") === target);
    if (idx >= 0) return idx;
  }
  return 0;
}

test.describe("Wave 3 Step 3.4 Acceptance (1440/390 Light/Dark + Fix 13 & Fix 14 P0-5)", () => {
  test.describe.configure({ mode: "serial" });

  test("1440/390 x Light/Dark core surfaces visual & overflow matrix", async ({
    browser,
    baseURL,
  }) => {
    const surfaces: Array<[string, string]> = [
      ["chat", "/chat"],
      ["reading", "/learning/reading"],
      ["mastery", "/learning/mastery"],
      ["diagnosis", "/learning/practice?tab=diagnosis"],
      ["bank", "/learning/practice?tab=bank"],
      ["co-writer", "/co-writer"],
      ["settings", "/settings/appearance"],
      ["knowledge-bases", "/knowledge-bases"],
    ];

    const viewports: Array<[string, { width: number; height: number }]> = [
      ["1440", { width: 1440, height: 900 }],
      ["390", { width: 390, height: 844 }],
    ];

    for (const theme of ["light", "dark"] as const) {
      for (const [vpName, viewport] of viewports) {
        const context = await browser.newContext({ baseURL, viewport });
        await context.addInitScript(
          ({ t }) => {
            localStorage.setItem("deeptutor-theme", t);
            localStorage.setItem("deeptutor-language", "zh");
            localStorage.setItem("deeptutor-response-language", "zh");
          },
          { t: theme },
        );
        const page = await context.newPage();
        const guards = attachNetworkAndConsoleGuards(page);

        for (const [slug, urlPath] of surfaces) {
          const res = await page.goto(urlPath, { waitUntil: "domcontentloaded" });
          expect(res?.ok(), `${theme}/${vpName}/${slug} status ok`).toBe(true);
          await expect(page.locator("body")).toBeVisible();
          await page
            .locator(
              "main h1, main textarea, [data-testid='review-scope-tree'], [data-testid='settings-page'], .ProseMirror",
            )
            .first()
            .waitFor({ state: "visible", timeout: 15_000 })
            .catch(() => {});
          await page.waitForTimeout(800);
          await assertThemeAndLayoutIntegrity(
            page,
            theme,
            viewport.width,
            `${theme}/${vpName}/${slug}`,
          );
          if (
            slug === "chat" ||
            slug === "diagnosis" ||
            slug === "bank" ||
            slug === "co-writer" ||
            slug === "reading"
          ) {
            await saveShot(page, `matrix-${theme}-${vpName}-${slug}.png`);
          }
        }

        guards.assertClean(`matrix-${theme}-${vpName}`);
        await context.close();
      }
    }
  });

  test("Fix 13 P0-5: new student 5-min main flow (subject -> placement -> study -> solve -> diagnosis delta)", async ({
    browser,
    baseURL,
  }) => {
    const flowStartedAt = Date.now();
    const context = await browser.newContext({
      baseURL,
      viewport: { width: 1440, height: 900 },
    });
    await context.addInitScript(() => {
      localStorage.setItem("deeptutor-theme", "light");
      localStorage.setItem("deeptutor-language", "zh");
      localStorage.setItem("deeptutor-response-language", "zh");
    });
    const page = await context.newPage();
    const guards = attachNetworkAndConsoleGuards(page);

    // 1. Open Diagnosis Workbench and select j_math
    await page.goto("/learning/practice?tab=diagnosis", {
      waitUntil: "domcontentloaded",
    });
    await expect(page.getByTestId("review-scope-tree")).toBeVisible({ timeout: 20_000 });
    const exploreBtn = page.getByTestId("review-tree-explore-more-btn");
    const jMathBtn = page.getByTestId("review-tree-subject-j_math");
    await expect(exploreBtn.or(jMathBtn).first()).toBeVisible({ timeout: 20_000 });
    if (!(await jMathBtn.isVisible().catch(() => false))) {
      await exploreBtn.click();
    }
    await jMathBtn.click();

    const kpiStrip = page.getByTestId("diagnosis-kpi-strip");
    await expect(kpiStrip).toBeVisible({ timeout: 20_000 });
    const initialKpiText = (await kpiStrip.innerText()).replace(/\s+/g, " ");
    await saveShot(page, "fix13-diagnosis-before-light-1440.png");

    // 2. Launch 3-min Placement -> Answer 1st item -> Skip remaining -> Zero-base fast finish
    await page.getByTestId("diagnosis-primary-cta-btn").click();
    await expect(page.getByTestId("stem-adaptive-placement-dialog")).toBeVisible({
      timeout: 15_000,
    });
    await page.getByTestId("stem-placement-start-btn").click();
    await expect(page.getByTestId("stem-placement-submit-item-btn")).toBeVisible({
      timeout: 15_000,
    });

    // Answer the first placement question
    const firstOption = page.getByTestId("stem-placement-option-A");
    if (await firstOption.isVisible().catch(() => false)) {
      await firstOption.click();
    } else {
      await page.getByTestId("stem-placement-short-input").fill("1");
    }
    await page.getByTestId("stem-placement-submit-item-btn").click();

    // Advance via skips until summary/done or dialog closes cleanly via ReviewWorkbenchShell.onApplied
    for (let step = 0; step < 6; step += 1) {
      const dialog = page.getByTestId("stem-adaptive-placement-dialog");
      if (!(await dialog.isVisible().catch(() => false))) break;
      const doneBtn = page.getByTestId("stem-placement-done-btn");
      if (await doneBtn.isVisible().catch(() => false)) {
        await doneBtn.click();
        break;
      }
      const zeroBaseBtn = page.getByTestId("stem-placement-zero-base-skip-btn");
      if (await zeroBaseBtn.isVisible().catch(() => false)) {
        await zeroBaseBtn.click();
        await page.waitForTimeout(400);
        continue;
      }
      const skipBtn = page.getByTestId("stem-placement-skip-item-btn");
      if (await skipBtn.isVisible().catch(() => false)) {
        await skipBtn.click();
        await page.waitForTimeout(300);
      } else {
        await page.waitForTimeout(250);
      }
    }
    await expect(page.getByTestId("stem-adaptive-placement-dialog")).toBeHidden({
      timeout: 20_000,
    });
    await saveShot(page, "fix13-placement-applied-light-1440.png");

    // 3. Navigate via Mastery Path index -> click the newly created j_math topic card -> study 1st KC -> solve >=1 question independently
    await page.goto("/learning/mastery", {
      waitUntil: "domcontentloaded",
    });
    const jMathTopicLink = page.locator('a[href*="/learning/mastery/stem_j_math"]').first();
    await expect(jMathTopicLink).toBeVisible({ timeout: 20_000 });
    await jMathTopicLink.click();
    const ladderBtn = page.getByTestId("mastery-ladder-trigger");
    await expect(ladderBtn).toBeVisible({ timeout: 20_000 });
    await ladderBtn.click();
    const ladderSection = page.getByTestId("mastery-worked-example-ladder-section");
    await expect(ladderSection).toBeVisible({ timeout: 15_000 });
    await expect(ladderSection.locator("input, textarea").first()).toBeVisible({
      timeout: 15_000,
    });
    const ladderText = (await ladderSection.innerText()).replace(/\s+/g, " ").trim();
    expect(ladderText).not.toContain("看你是否已经掌握");
    expect(ladderText).not.toContain("____看你");
    expect(ladderText).not.toMatch(/^____$/m);
    expect(ladderText.length).toBeGreaterThan(10);

    // Trigger Module 1 Boss Checkpoint (deterministic STEM items, KaTeX rendered)
    const bossTrigger = page.getByTestId("chapter-boss-trigger-btn").first();
    await bossTrigger.click();
    await expect(page.getByTestId("chapter-boss-submit-btn")).toBeVisible({
      timeout: 20_000,
    });

    const bossQuestions = page.locator('[data-testid^="boss-question-"]');
    const qCount = await bossQuestions.count();
    expect(qCount).toBeGreaterThanOrEqual(1);
    for (let i = 0; i < qCount; i += 1) {
      const qBox: Locator = bossQuestions.nth(i);
      const qText = await qBox.innerText();
      const opts = qBox.locator("button");
      const optCount = await opts.count();
      if (optCount > 0) {
        const optTexts: string[] = [];
        for (let j = 0; j < optCount; j += 1) {
          optTexts.push(await opts.nth(j).innerText());
        }
        const chosenIdx = solveJMathQuestionFromDom(qText, optTexts);
        await opts.nth(chosenIdx).click();
      } else {
        await qBox.locator("input").fill("1");
      }
    }
    await saveShot(page, "fix13-checkpoint-filled-light-1440.png");
    await page.getByTestId("chapter-boss-submit-btn").click();
    await expect(page.getByTestId("chapter-boss-result-panel")).toBeVisible({
      timeout: 20_000,
    });
    await saveShot(page, "fix13-checkpoint-result-light-1440.png");

    // 4. Return to Diagnosis Panel and verify visible change (covered_kcs / graded changed)
    await page.goto("/learning/practice?tab=diagnosis", {
      waitUntil: "domcontentloaded",
    });
    await expect(page.getByTestId("review-scope-tree")).toBeVisible({ timeout: 20_000 });
    const exploreAfter = page.getByTestId("review-tree-explore-more-btn");
    const jMathAfter = page.getByTestId("review-tree-subject-j_math");
    await expect(exploreAfter.or(jMathAfter).first()).toBeVisible({ timeout: 20_000 });
    if (!(await jMathAfter.isVisible().catch(() => false))) {
      await exploreAfter.click();
    }
    await jMathAfter.click();
    await expect(page.getByTestId("diagnosis-kpi-strip")).toBeVisible({ timeout: 20_000 });
    await page.waitForTimeout(500);
    const afterKpiText = (await page.getByTestId("diagnosis-kpi-strip").innerText()).replace(
      /\s+/g,
      " ",
    );
    expect(afterKpiText).not.toEqual(initialKpiText);
    await expect(page.locator("body")).not.toContainText("mastery_path_busy");
    await expect(page.locator("body")).not.toContainText("补缺任务栈已满");
    await expect(page.locator("body")).not.toContainText("支线栈已满");
    await assertThemeAndLayoutIntegrity(page, "light", 1440, "fix13-diagnosis-after-1440");
    await saveShot(page, "fix13-diagnosis-after-light-1440.png");

    // Verify 390px mobile rendering of populated diagnosis panel
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(400);
    await assertThemeAndLayoutIntegrity(page, "light", 390, "fix13-diagnosis-after-390");
    await saveShot(page, "fix13-diagnosis-after-light-390.png");

    // Fix 16-2 E2E check: clicking prerequisite detour (if surfaced) never shows false "支线栈已满",
    // and clicking any misconception sample opens the question attempt drawer cleanly.
    await page.setViewportSize({ width: 1440, height: 900 });
    const detourBtn = page.getByTestId("diagnosis-launch-detour-0");
    if (await detourBtn.isVisible().catch(() => false)) {
      await detourBtn.click();
      await page.waitForTimeout(400);
      await expect(page.locator("body")).not.toContainText("补缺任务栈已满");
      await expect(page.locator("body")).not.toContainText("支线栈已满");
      if (!page.url().includes("/learning/practice")) {
        await page.goto("/learning/practice?tab=diagnosis", {
          waitUntil: "domcontentloaded",
        });
        await expect(page.getByTestId("review-scope-tree")).toBeVisible({ timeout: 20_000 });
        const jMathBack = page.getByTestId("review-tree-subject-j_math");
        if (await jMathBack.isVisible().catch(() => false)) {
          await jMathBack.click();
          await expect(page.getByTestId("diagnosis-kpi-strip")).toBeVisible({ timeout: 20_000 });
        }
      }
    }
    const sampleBtn = page.locator('[data-testid="subject-diagnosis-panel"] button', {
      hasText: /^#\d+$/,
    }).first();
    if (await sampleBtn.isVisible().catch(() => false)) {
      await sampleBtn.click();
      await expect(page.getByTestId("question-attempt-drawer")).toBeVisible({ timeout: 15_000 });
    }

    const elapsedMs = Date.now() - flowStartedAt;
    expect(elapsedMs, "Fix 13 P0-5 flow exceeded 5 minutes").toBeLessThan(300_000);
    guards.assertClean("fix13-p05");
    await context.close();

    // Verify Dark Night Study rendering of populated diagnosis panel in clean dark context
    const darkCtx = await browser.newContext({
      baseURL,
      viewport: { width: 1440, height: 900 },
    });
    await darkCtx.addInitScript(() => {
      localStorage.setItem("deeptutor-theme", "dark");
      localStorage.setItem("deeptutor-language", "zh");
      localStorage.setItem("deeptutor-response-language", "zh");
    });
    const darkPage = await darkCtx.newPage();
    const darkGuards = attachNetworkAndConsoleGuards(darkPage);
    await darkPage.goto("/learning/practice?tab=diagnosis", {
      waitUntil: "domcontentloaded",
    });
    await expect(darkPage.getByTestId("review-tree-subject-j_math")).toBeVisible({
      timeout: 20_000,
    });
    await darkPage.getByTestId("review-tree-subject-j_math").click();
    await expect(darkPage.getByTestId("diagnosis-kpi-strip")).toBeVisible({
      timeout: 20_000,
    });
    await darkPage.waitForTimeout(400);
    await assertThemeAndLayoutIntegrity(
      darkPage,
      "dark",
      1440,
      "fix13-diagnosis-after-dark-1440",
    );
    await saveShot(darkPage, "fix13-diagnosis-after-dark-1440.png");
    darkGuards.assertClean("fix13-p05-dark");
    await darkCtx.close();
  });
});
