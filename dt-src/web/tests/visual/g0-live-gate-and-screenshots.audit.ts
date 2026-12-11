import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";
import {
  assertAxeContrastZeroViolations,
  assertCleanKatexDom,
  assertHomeComposerWithinViewport,
  assertPdfBodyNotOccluded,
  assertRatchetWithinBaseline,
  assertRatchetZeroViolations,
  assertTopbarBreadcrumbNoOverlap,
  assertWhiteboardChartHeadingsWidth,
  attachUnexpectedHttpErrorGuard,
  collectRatchetMetrics,
  G0_RATCHET_REFERENCE_BASELINES,
  type G0RatchetMetrics,
  type HttpAllowlistRule,
} from "./g0-gates";

const LIVE_BASE_URL = (
  process.env.G0_LIVE_BASE_URL ||
  process.env.WEB_BASE_URL ||
  ""
).trim();

const LIVE_BACKEND_URL = (
  process.env.G0_BACKEND_URL || "http://127.0.0.1:18001"
).trim();

const SHOT_DIR = (
  process.env.G0_SHOT_DIR || path.join(os.tmpdir(), "lucern-g0-live-shots")
).trim();

const RATCHET_BASELINE_FILE = (
  process.env.G0_RATCHET_BASELINE_FILE || ""
).trim();

function assertSafeIsolatedUrls(webUrl: string, backendUrl: string): void {
  for (const labelAndUrl of [
    ["WEB_BASE_URL/G0_LIVE_BASE_URL", webUrl],
    ["G0_BACKEND_URL", backendUrl],
  ] as const) {
    const [label, raw] = labelAndUrl;
    if (!raw) continue;
    const parsed = new URL(raw);
    if (parsed.port === "8001" || parsed.port === "3782") {
      throw new Error(
        `${label} targets forbidden live desktop port ${parsed.port} (${raw}). Use isolated ports 18001/13782 only.`,
      );
    }
  }
}

interface KpTarget {
  index: number;
  kpId: string;
  subjectId: string;
  stage: "learn" | "practice";
  note: string;
}

const TRACK_E1_KPS: readonly KpTarget[] = [
  { index: 1, kpId: "h_chem.u02.t05.s1", subjectId: "h_chem", stage: "practice", note: "MnO2 + HCl limiting reagent & dilute stop" },
  { index: 2, kpId: "j_chem.u01.t01.s2", subjectId: "j_chem", stage: "practice", note: "Physical vs chemical change branching" },
  { index: 3, kpId: "h_chem.u04.t01.s3", subjectId: "h_chem", stage: "practice", note: "SO2/CO2 verification reagent sequence" },
  { index: 4, kpId: "j_chem.u06.t06.s2", subjectId: "j_chem", stage: "practice", note: "CO metal oxide reduction metal param" },
  { index: 5, kpId: "h_phys.u08.t03.s3", subjectId: "h_phys", stage: "practice", note: "Momentum conservation bar length equality" },
  { index: 6, kpId: "j_phys.u09.t03.s3", subjectId: "j_phys", stage: "practice", note: "Thermometer column height matches temp_c" },
  { index: 7, kpId: "h_math.u11.t05.s2", subjectId: "h_math", stage: "practice", note: "Parabola y^2=2px axis alignment" },
  { index: 8, kpId: "h_math.u10.t01.s1", subjectId: "h_math", stage: "practice", note: "45-deg inclination 1:1 axis scale" },
  { index: 9, kpId: "h_math.u10.t04.s3", subjectId: "h_math", stage: "practice", note: "Conic eccentricity e=0 circle label/path" },
  { index: 10, kpId: "u_prob.u10.t01.s4", subjectId: "u_prob", stage: "practice", note: "Overlapping normal distributions beta > 0" },
  { index: 11, kpId: "u_prob.u10.t07.s3", subjectId: "u_prob", stage: "practice", note: "ANOVA alpha=5%, non-zero F, no -0.00" },
  { index: 12, kpId: "u_prob.u11.t01.s2", subjectId: "u_prob", stage: "practice", note: "Regression/ANOVA F-curve domain normalization" },
  { index: 13, kpId: "j_math.u08.t09.s1", subjectId: "j_math", stage: "practice", note: "Evaluated Pythagorean triple integers" },
  { index: 14, kpId: "j_chem.u08.t07.s2", subjectId: "j_chem", stage: "practice", note: "Crude salt purification kit binding" },
  { index: 15, kpId: "h_chem.u02.t06.s2", subjectId: "h_chem", stage: "practice", note: "Avogadro constant 6.022e23" },
  { index: 16, kpId: "h_math.u01.t08.s1", subjectId: "h_math", stage: "practice", note: "No raw vsq template placeholder or truncated option" },
];

const NAKED_LATEX_KPS: readonly KpTarget[] = [
  { index: 1, kpId: "h_chem.u13.t07.s1", subjectId: "h_chem", stage: "practice", note: "Wrapped \\text{O}_2 in stem" },
  { index: 2, kpId: "h_bio.u07.t06.s2", subjectId: "h_bio", stage: "learn", note: "Whiteboard symbol card 多肽 without raw $" },
  { index: 3, kpId: "h_bio.u02.t04.s2", subjectId: "h_bio", stage: "learn", note: "Whiteboard symbol card 蛋白质 without raw $" },
  { index: 4, kpId: "h_chem.u03.t08.s2", subjectId: "h_chem", stage: "practice", note: "Wrapped \\text{N}_2 in stem" },
  { index: 5, kpId: "j_chem.u01.t07.s3", subjectId: "j_chem", stage: "learn", note: "Whiteboard symbol cards & hero 无核心公式 without $" },
  { index: 6, kpId: "j_chem.u08.t07.s2", subjectId: "j_chem", stage: "learn", note: "Whiteboard symbol cards 精盐质量/粗盐质量 without $" },
  { index: 7, kpId: "u_calc.u07.t11.s2", subjectId: "u_calc", stage: "practice", note: "Plain Chinese context 盐水混合问题 without $" },
  { index: 8, kpId: "h_chem.u11.t06.s4", subjectId: "h_chem", stage: "practice", note: "Wrapped CH3CH2CH2CH2Cl formula" },
  { index: 9, kpId: "j_math.u10.t07.s3", subjectId: "j_math", stage: "practice", note: "Plain 85分 / 分 without raw $" },
];

const LIVE_HTTP_ALLOWLIST: HttpAllowlistRule[] = [
  /\/favicon\.ico(?:\?|$)/,
  // Explicit allowlist only for deliberate unconfigured-key probes (e.g. model connection test)
  /\/api\/settings\/(?:llm|providers)\/[^/]+\/probe(?:\?|$)/,
];

function liveUrl(routePath: string): string {
  return new URL(routePath, LIVE_BASE_URL).toString();
}

async function applyClientPrefs(
  page: Page,
  prefs: { theme?: "light" | "dark"; language?: "zh" | "en"; wizardDismissed?: boolean },
): Promise<void> {
  await page.addInitScript(
    ({ theme, language, wizardDismissed }) => {
      if (theme) localStorage.setItem("deeptutor-theme", theme);
      if (language) {
        localStorage.setItem("deeptutor-language", language);
        localStorage.setItem("deeptutor-response-language", language);
      }
      if (wizardDismissed === false) {
        localStorage.removeItem("deeptutor-onboarding-dismissed");
      }
    },
    prefs,
  );
}

async function waitForPageSettled(page: Page, waitSelector?: string): Promise<void> {
  await page.waitForLoadState("networkidle", { timeout: 8_000 }).catch(() => {});
  if (waitSelector) {
    await page.locator(waitSelector).first().waitFor({ state: "visible", timeout: 15_000 }).catch(() => {});
  }
  await page.waitForTimeout(500);
}

const E1_DIAGRAM_EXPAND_KPS = new Set<string>([
  "h_phys.u08.t03.s3",
  "j_phys.u09.t03.s3",
  "h_math.u11.t05.s2",
  "h_math.u10.t01.s1",
  "h_math.u10.t04.s3",
  "u_prob.u10.t01.s4",
  "u_prob.u10.t07.s3",
  "u_prob.u11.t01.s2",
  "j_chem.u08.t07.s2",
]);

async function expandStepScaffoldDiagramIfCollapsed(page: Page): Promise<void> {
  const toggle = page.getByTestId("step-scaffold-diagram-toggle").first();
  if ((await toggle.count()) > 0 && (await toggle.isVisible())) {
    const expanded = await toggle.getAttribute("aria-expanded");
    if (expanded !== "true") {
      await toggle.click();
      await page.waitForTimeout(500);
    }
    return;
  }
  const fallbackBtn = page
    .locator("button")
    .filter({ hasText: /展开演示|Show interactive/i })
    .first();
  if ((await fallbackBtn.count()) > 0 && (await fallbackBtn.isVisible())) {
    const expanded = await fallbackBtn.getAttribute("aria-expanded");
    if (expanded !== "true") {
      await fallbackBtn.click();
      await page.waitForTimeout(500);
    }
  }
}

async function dismissOnboardingIfVisible(page: Page): Promise<void> {
  const wizard = page.getByTestId("first-run-model-wizard");
  if ((await wizard.count()) > 0 && (await wizard.first().isVisible())) {
    const closeBtn = wizard
      .first()
      .locator("button")
      .filter({ hasText: /Close|关闭|跳过|稍后/i })
      .first();
    if ((await closeBtn.count()) > 0) {
      await closeBtn.click();
      await page.waitForTimeout(300);
    }
  }
}

async function ensureSubjectPathId(
  page: Page,
  subjectId: string,
  cache: Map<string, string>,
): Promise<string> {
  const cached = cache.get(subjectId);
  if (cached) return cached;

  const listRes = await page.request.get(liveUrl("/api/mastery-paths/topics"));
  if (listRes.ok()) {
    const data = (await listRes.json()) as {
      items?: Array<{ path_id?: string; atlas_subject_id?: string }>;
      topics?: Array<{ path_id?: string; atlas_subject_id?: string }>;
    };
    const items = data.items ?? data.topics ?? [];
    for (const item of items) {
      if (item.atlas_subject_id && item.path_id) {
        cache.set(item.atlas_subject_id, item.path_id);
      }
    }
    const existing = cache.get(subjectId);
    if (existing) return existing;
  }

  const commitRes = await page.request.post(
    liveUrl("/api/mastery-paths/stem-atlas/placement/commit"),
    {
      data: {
        path_id: "",
        subject_id: subjectId,
        zero_base_fast_start: true,
        language: "zh",
      },
    },
  );
  expect(
    commitRes.ok(),
    `Failed to initialize STEM subject ${subjectId} via placement/commit (${commitRes.status()})`,
  ).toBe(true);
  const payload = (await commitRes.json()) as { path_id?: string };
  expect(payload.path_id, `Missing path_id for ${subjectId}`).toBeTruthy();
  cache.set(subjectId, payload.path_id!);
  return payload.path_id!;
}

async function ensureReadingWorkspaceId(page: Page): Promise<string | null> {
  const wsRes = await page.request.get(liveUrl("/api/reading/workspaces"));
  if (wsRes.ok()) {
    const data = (await wsRes.json()) as {
      workspaces?: Array<{ workspace_id?: string; id?: string }>;
    };
    const first = data.workspaces?.[0];
    if (first?.workspace_id || first?.id) {
      return (first.workspace_id || first.id)!;
    }
  }

  const statusRes = await page.request.get(liveUrl("/api/practice/sample-packs/status"));
  if (statusRes.ok()) {
    const statusData = (await statusRes.json()) as {
      packs?: Array<{ pack_id?: string; id?: string }>;
    };
    const packId = statusData.packs?.[0]?.pack_id || statusData.packs?.[0]?.id;
    if (packId) {
      await page.request.post(liveUrl("/api/practice/sample-packs/install"), {
        data: { pack_id: packId, language: "zh" },
      });
      const retryRes = await page.request.get(liveUrl("/api/reading/workspaces"));
      if (retryRes.ok()) {
        const retryData = (await retryRes.json()) as {
          workspaces?: Array<{ workspace_id?: string; id?: string }>;
        };
        const ws = retryData.workspaces?.[0];
        if (ws?.workspace_id || ws?.id) return (ws.workspace_id || ws.id)!;
      }
    }
  }
  return null;
}

function addRatchetTotals(acc: G0RatchetMetrics, delta: G0RatchetMetrics): void {
  (Object.keys(acc) as Array<keyof G0RatchetMetrics>).forEach((k) => {
    acc[k] += delta[k];
  });
}

test.describe("G0_Live_HardGates_Ratchet_And_Screenshots", () => {
  test.describe.configure({ mode: "serial" });
  test.skip(
    !LIVE_BASE_URL,
    "Offline mode: set G0_LIVE_BASE_URL or WEB_BASE_URL=http://127.0.0.1:13782 to run live G0 gates and After screenshots.",
  );

  test("runs all 12 shell scenarios, 16 Track E1 KPs, 9 naked-LaTeX KPs, hard gates, and ratchet baseline", async ({
    browser,
  }) => {
    test.setTimeout(600_000);
    assertSafeIsolatedUrls(LIVE_BASE_URL, LIVE_BACKEND_URL);

    const shellDir = path.join(SHOT_DIR, "shell");
    const e1Dir = path.join(SHOT_DIR, "e1");
    const nakedDir = path.join(SHOT_DIR, "naked-latex");
    fs.mkdirSync(shellDir, { recursive: true });
    fs.mkdirSync(e1Dir, { recursive: true });
    fs.mkdirSync(nakedDir, { recursive: true });

    const subjectToPathId = new Map<string, string>();
    const totals: G0RatchetMetrics = {
      svgGeorgiaOldStyleNumerals: 0,
      svgChinesePseudoItalic: 0,
      svgFlatSubscripts: 0,
      svgTextPrimitiveOverlapGt2Px: 0,
      chemKatexItalicElements: 0,
    };
    const perPageRatchet: Array<{
      id: string;
      route: string;
      metrics: G0RatchetMetrics;
      samples: Record<keyof G0RatchetMetrics, string[]>;
    }> = [];
    const screenshotsTaken: string[] = [];
    const hardGateFailures: Array<{ scenario: string; error: string }> = [];
    const scenarioStatuses: Array<{ scenario: string; status: "pass" | "fail"; error?: string }> = [];

    const runScenario = async (scenario: string, fn: () => Promise<void>) => {
      try {
        await fn();
        scenarioStatuses.push({ scenario, status: "pass" });
      } catch (err) {
        const msg = err instanceof Error ? err.message : String(err);
        hardGateFailures.push({ scenario, error: msg });
        scenarioStatuses.push({ scenario, status: "fail", error: msg });
      }
    };

    const recordShot = async (page: Page, targetPath: string) => {
      await page.screenshot({ path: targetPath, fullPage: false });
      screenshotsTaken.push(targetPath);
    };

    const runRatchet = async (page: Page, id: string, route: string, isChemistry = false) => {
      const scan = await collectRatchetMetrics(page, { isChemistry });
      addRatchetTotals(totals, scan.metrics);
      perPageRatchet.push({
        id,
        route,
        metrics: scan.metrics,
        samples: scan.samples,
      });
    };

    // Helper for isolated context per theme/language
    const withPage = async (
      opts: {
        width: number;
        height: number;
        theme: "light" | "dark";
        language: "zh" | "en";
        wizardDismissed?: boolean;
      },
      fn: (page: Page, httpGuard: ReturnType<typeof attachUnexpectedHttpErrorGuard>) => Promise<void>,
    ) => {
      const ctx = await browser.newContext({
        viewport: { width: opts.width, height: opts.height },
      });
      const page = await ctx.newPage();
      await applyClientPrefs(page, {
        theme: opts.theme,
        language: opts.language,
        wizardDismissed: opts.wizardDismissed,
      });
      const httpGuard = attachUnexpectedHttpErrorGuard(page, {
        allowlist: LIVE_HTTP_ALLOWLIST,
      });
      try {
        await fn(page, httpGuard);
      } finally {
        await ctx.close();
      }
    };

    // Seed core physics/chem/math subjects up front for S6-S9 & S12a (>8 modules)
    await withPage({ width: 1280, height: 800, theme: "light", language: "zh" }, async (page) => {
      await ensureSubjectPathId(page, "h_phys", subjectToPathId);
      await ensureSubjectPathId(page, "h_chem", subjectToPathId);
      await ensureSubjectPathId(page, "h_math", subjectToPathId);
    });
    const physPathId = subjectToPathId.get("h_phys")!;

    // S1: Onboarding Dark Mode
    await runScenario("S1_Onboarding_Dark", () =>
      withPage(
        { width: 1280, height: 800, theme: "dark", language: "zh", wizardDismissed: false },
        async (page, httpGuard) => {
          await page.goto(liveUrl("/chat"), { waitUntil: "domcontentloaded" });
          await waitForPageSettled(page);
          await recordShot(page, path.join(shellDir, "s01-onboarding-dark.png"));
          await assertCleanKatexDom(page, "S1_Onboarding_Dark");
          await assertAxeContrastZeroViolations(page, "S1_Onboarding_Dark");
          httpGuard.assertZeroErrors("S1_Onboarding_Dark");
        },
      ),
    );

    // S2: Home 1440x900
    await runScenario("S2_Home_1440x900", () =>
      withPage({ width: 1440, height: 900, theme: "light", language: "zh" }, async (page, httpGuard) => {
        await page.goto(liveUrl("/chat"), { waitUntil: "domcontentloaded" });
        await waitForPageSettled(page);
        await dismissOnboardingIfVisible(page);
        await waitForPageSettled(page, ".dt-composer-surface");
        await recordShot(page, path.join(shellDir, "s02-home-1440x900.png"));
        await assertHomeComposerWithinViewport(page, "S2_Home_1440x900");
        await assertCleanKatexDom(page, "S2_Home_1440x900");
        await assertAxeContrastZeroViolations(page, "S2_Home_1440x900");
        httpGuard.assertZeroErrors("S2_Home_1440x900");
      }),
    );

    // S3: Home 1024x768
    await runScenario("S3_Home_1024x768", () =>
      withPage({ width: 1024, height: 768, theme: "light", language: "zh" }, async (page, httpGuard) => {
        await page.goto(liveUrl("/chat"), { waitUntil: "domcontentloaded" });
        await waitForPageSettled(page);
        await dismissOnboardingIfVisible(page);
        await waitForPageSettled(page, ".dt-composer-surface");
        await recordShot(page, path.join(shellDir, "s03-home-1024x768.png"));
        await assertHomeComposerWithinViewport(page, "S3_Home_1024x768");
        await assertCleanKatexDom(page, "S3_Home_1024x768");
        await assertAxeContrastZeroViolations(page, "S3_Home_1024x768");
        httpGuard.assertZeroErrors("S3_Home_1024x768");
      }),
    );

    // S4: Course Hub (zh)
    await runScenario("S4_CourseHub_ZH", () =>
      withPage({ width: 1280, height: 800, theme: "light", language: "zh" }, async (page, httpGuard) => {
        await page.goto(liveUrl("/learning/mastery"), { waitUntil: "domcontentloaded" });
        await waitForPageSettled(page, '[data-testid="course-hub-grid"]');
        await recordShot(page, path.join(shellDir, "s04-course-hub-zh.png"));
        await assertTopbarBreadcrumbNoOverlap(page, "S4_CourseHub_ZH");
        await assertCleanKatexDom(page, "S4_CourseHub_ZH");
        await assertAxeContrastZeroViolations(page, "S4_CourseHub_ZH");
        httpGuard.assertZeroErrors("S4_CourseHub_ZH");
      }),
    );

    // S5: Course Hub (en)
    await runScenario("S5_CourseHub_EN", () =>
      withPage({ width: 1280, height: 800, theme: "light", language: "en" }, async (page, httpGuard) => {
        await page.goto(liveUrl("/learning/mastery"), { waitUntil: "domcontentloaded" });
        await waitForPageSettled(page, '[data-testid="course-hub-grid"]');
        await recordShot(page, path.join(shellDir, "s05-course-hub-en.png"));
        await assertTopbarBreadcrumbNoOverlap(page, "S5_CourseHub_EN");
        await assertCleanKatexDom(page, "S5_CourseHub_EN");
        await assertAxeContrastZeroViolations(page, "S5_CourseHub_EN");
        httpGuard.assertZeroErrors("S5_CourseHub_EN");
      }),
    );

    // S6: Path Detail (1024x768)
    await runScenario("S6_PathDetail_1024x768", () =>
      withPage({ width: 1024, height: 768, theme: "light", language: "zh" }, async (page, httpGuard) => {
        await page.goto(liveUrl(`/learning/mastery/${encodeURIComponent(physPathId)}`), {
          waitUntil: "domcontentloaded",
        });
        await waitForPageSettled(page);
        await recordShot(page, path.join(shellDir, "s06-path-detail-1024x768.png"));
        await assertTopbarBreadcrumbNoOverlap(page, "S6_PathDetail_1024x768");
        await assertCleanKatexDom(page, "S6_PathDetail_1024x768");
        await assertAxeContrastZeroViolations(page, "S6_PathDetail_1024x768");
        httpGuard.assertZeroErrors("S6_PathDetail_1024x768");
      }),
    );

    // S7: Path Detail (Dark)
    await runScenario("S7_PathDetail_Dark", () =>
      withPage({ width: 1280, height: 800, theme: "dark", language: "zh" }, async (page, httpGuard) => {
        await page.goto(liveUrl(`/learning/mastery/${encodeURIComponent(physPathId)}`), {
          waitUntil: "domcontentloaded",
        });
        await waitForPageSettled(page);
        await recordShot(page, path.join(shellDir, "s07-path-detail-dark.png"));
        await assertTopbarBreadcrumbNoOverlap(page, "S7_PathDetail_Dark");
        await assertCleanKatexDom(page, "S7_PathDetail_Dark");
        await assertAxeContrastZeroViolations(page, "S7_PathDetail_Dark");
        httpGuard.assertZeroErrors("S7_PathDetail_Dark");
      }),
    );

    // S8: Whiteboard (1024x768)
    await runScenario("S8_Whiteboard_1024x768", () =>
      withPage({ width: 1024, height: 768, theme: "light", language: "zh" }, async (page, httpGuard) => {
        const route = `/learning/mastery/${encodeURIComponent(physPathId)}/sessions/new?kc=${encodeURIComponent("h_phys.u08.t03.s3")}&stage=learn`;
        await page.goto(liveUrl(route), { waitUntil: "domcontentloaded" });
        await waitForPageSettled(page, '[data-testid^="wb-chart-"]');
        await recordShot(page, path.join(shellDir, "s08-whiteboard-1024x768.png"));
        await assertWhiteboardChartHeadingsWidth(page, "S8_Whiteboard_1024x768", 160, {
          requireCharts: true,
        });
        await assertTopbarBreadcrumbNoOverlap(page, "S8_Whiteboard_1024x768");
        await assertCleanKatexDom(page, "S8_Whiteboard_1024x768");
        await assertAxeContrastZeroViolations(page, "S8_Whiteboard_1024x768");
        await runRatchet(page, "S8_Whiteboard_1024x768", route, false);
        httpGuard.assertZeroErrors("S8_Whiteboard_1024x768");
      }),
    );

    // S9: Mastery Direct Link
    await runScenario("S9_MasteryDirectLink", () =>
      withPage({ width: 1280, height: 800, theme: "light", language: "zh" }, async (page, httpGuard) => {
        const route = `/learning/mastery/${encodeURIComponent(physPathId)}/sessions/new?kc=${encodeURIComponent("h_phys.u08.t03.s3")}&stage=practice`;
        await page.goto(liveUrl(route), { waitUntil: "domcontentloaded" });
        await waitForPageSettled(page, '[data-testid="step-scaffold-card"], [data-testid="mastery-question-card"], [data-testid="practice-session-header"]');
        await recordShot(page, path.join(shellDir, "s09-mastery-direct-link.png"));
        const bodyText = await page.locator("body").innerText();
        expect(bodyText).not.toMatch(/belongs to a different topic|属于另一个主题/i);
        await assertCleanKatexDom(page, "S9_MasteryDirectLink");
        await assertAxeContrastZeroViolations(page, "S9_MasteryDirectLink");
        httpGuard.assertZeroErrors("S9_MasteryDirectLink");
      }),
    );

    // S10: PDF Reading (1024x768 Dark)
    await runScenario("S10_PdfReading_1024x768_Dark", () =>
      withPage({ width: 1024, height: 768, theme: "dark", language: "zh" }, async (page, httpGuard) => {
        const wsId = await ensureReadingWorkspaceId(page);
        if (wsId) {
          await page.goto(liveUrl(`/learning/reading/${encodeURIComponent(wsId)}`), {
            waitUntil: "domcontentloaded",
          });
          await waitForPageSettled(page, ".dt-pdf-page");
          await recordShot(page, path.join(shellDir, "s10-pdf-reading-1024x768-dark.png"));
          await assertPdfBodyNotOccluded(page, "S10_PdfReading_1024x768_Dark");
        } else {
          await page.goto(liveUrl("/learning/reading/materials"), {
            waitUntil: "domcontentloaded",
          });
          await waitForPageSettled(page);
          await recordShot(page, path.join(shellDir, "s10-pdf-reading-1024x768-dark.png"));
        }
        await assertCleanKatexDom(page, "S10_PdfReading_1024x768_Dark");
        await assertAxeContrastZeroViolations(page, "S10_PdfReading_1024x768_Dark");
        httpGuard.assertZeroErrors("S10_PdfReading_1024x768_Dark");
      }),
    );

    // S11a: Lab (verify canvas + sliders fit above the fold)
    await runScenario("S11a_Lab", () =>
      withPage({ width: 1280, height: 800, theme: "light", language: "zh" }, async (page, httpGuard) => {
        await page.goto(liveUrl("/learning/lab"), { waitUntil: "domcontentloaded" });
        await waitForPageSettled(page, '[data-testid="interactive-math-lab"]');
        await recordShot(page, path.join(shellDir, "s11a-lab.png"));
        const sliderCheck = await page.evaluate(() => {
          const sliders = [
            ...document.querySelectorAll<HTMLElement>('[role="slider"], input[type="range"]'),
          ].filter((el) => {
            const cs = getComputedStyle(el);
            if (cs.display === "none" || cs.visibility === "hidden") return false;
            const r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0;
          });
          return {
            viewportHeight: window.innerHeight,
            totalVisible: sliders.length,
            withinFoldCount: sliders.filter((el) => {
              const r = el.getBoundingClientRect();
              return r.top >= 0 && r.bottom <= window.innerHeight;
            }).length,
          };
        });
        expect(sliderCheck.totalVisible, "S11a_Lab: expected visible slider in Lab").toBeGreaterThan(0);
        expect(
          sliderCheck.withinFoldCount,
          `S11a_Lab: expected at least one slider with bottom <= viewport.height (${sliderCheck.viewportHeight})`,
        ).toBeGreaterThan(0);
        await assertTopbarBreadcrumbNoOverlap(page, "S11a_Lab");
        await assertCleanKatexDom(page, "S11a_Lab");
        await assertAxeContrastZeroViolations(page, "S11a_Lab");
        await runRatchet(page, "S11a_Lab", "/learning/lab", false);
        httpGuard.assertZeroErrors("S11a_Lab");
      }),
    );

    // S11b: Calc 300
    await runScenario("S11b_Calc300", () =>
      withPage({ width: 1280, height: 800, theme: "light", language: "zh" }, async (page, httpGuard) => {
        await page.goto(liveUrl("/learning/practice?tab=calc300"), { waitUntil: "domcontentloaded" });
        await waitForPageSettled(page);
        await recordShot(page, path.join(shellDir, "s11b-calc300.png"));
        await assertCleanKatexDom(page, "S11b_Calc300");
        await assertAxeContrastZeroViolations(page, "S11b_Calc300");
        await runRatchet(page, "S11b_Calc300", "/learning/practice?tab=calc300", false);
        httpGuard.assertZeroErrors("S11b_Calc300");
      }),
    );

    // S12a: Subject Diagnosis (>8-module bar matrix) & Exam Heatmap
    await runScenario("S12a_Diagnosis_Heatmap", () =>
      withPage({ width: 1280, height: 800, theme: "light", language: "zh" }, async (page, httpGuard) => {
        await page.goto(liveUrl("/learning/practice?tab=diagnosis"), {
          waitUntil: "domcontentloaded",
        });
        await waitForPageSettled(page, '[data-testid="subject-diagnosis-panel"]');

        const panel = page.getByTestId("subject-diagnosis-panel");
        const multiModCard = panel
          .locator("button")
          .filter({ hasText: /高中数学|高等数学|High School Math|Calculus/i })
          .first();
        if ((await multiModCard.count()) > 0 && (await multiModCard.isVisible())) {
          await multiModCard.click();
          await waitForPageSettled(page, '[data-testid="diagnosis-charts-grid"]');
        } else {
          await page.goto(liveUrl("/learning/practice?tab=diagnosis&subjectId=h_math"), {
            waitUntil: "domcontentloaded",
          });
          await waitForPageSettled(page, '[data-testid="diagnosis-charts-grid"]');
        }

        await recordShot(page, path.join(shellDir, "s12a-diagnosis-matrix.png"));

        // Switch to Exam Heatmap tab if tabbed or scroll heatmap into view if inline
        const heatmapTab = page
          .locator('[role="tab"], button')
          .filter({ hasText: /考情热力图|Exam Heatmap|热力图/i })
          .first();
        if ((await heatmapTab.count()) > 0 && (await heatmapTab.isVisible())) {
          await heatmapTab.click();
          await waitForPageSettled(page);
        } else {
          const heatmapNode = page.locator('[data-testid*="heatmap"], [data-testid*="quadrant"]').first();
          if ((await heatmapNode.count()) > 0) {
            await heatmapNode.scrollIntoViewIfNeeded().catch(() => {});
            await page.waitForTimeout(300);
          }
        }
        await recordShot(page, path.join(shellDir, "s12a-diagnosis-heatmap.png"));

        await assertCleanKatexDom(page, "S12a_Diagnosis_Heatmap");
        await assertAxeContrastZeroViolations(page, "S12a_Diagnosis_Heatmap");
        await runRatchet(page, "S12a_Diagnosis_Heatmap", "/learning/practice?tab=diagnosis&subjectId=h_math", false);
        httpGuard.assertZeroErrors("S12a_Diagnosis_Heatmap");
      }),
    );

    // S12b: Settings (ZH reload persistence + WebDAV visible toggle label)
    await runScenario("S12b_Settings_ZH_WebDAV", () =>
      withPage({ width: 1280, height: 800, theme: "light", language: "zh" }, async (page, httpGuard) => {
        await page.goto(liveUrl("/settings"), { waitUntil: "domcontentloaded" });
        await waitForPageSettled(page);
        await page.reload({ waitUntil: "domcontentloaded" });
        await waitForPageSettled(page);
        const htmlLang = await page.locator("html").getAttribute("lang");
        expect(htmlLang?.toLowerCase()).toMatch(/^zh/);
        await assertCleanKatexDom(page, "S12b_Settings_General");
        await assertAxeContrastZeroViolations(page, "S12b_Settings_General");

        await page.goto(liveUrl("/settings/sync"), { waitUntil: "domcontentloaded" });
        await waitForPageSettled(page);
        await recordShot(page, path.join(shellDir, "s12b-settings.png"));
        await assertCleanKatexDom(page, "S12b_Settings_WebDAV");
        await assertAxeContrastZeroViolations(page, "S12b_Settings_WebDAV");
        httpGuard.assertZeroErrors("S12b_Settings_ZH_WebDAV");
      }),
    );

    // All 16 Track E1 error KPs
    await withPage({ width: 1280, height: 800, theme: "light", language: "zh" }, async (page, httpGuard) => {
      for (const kp of TRACK_E1_KPS) {
        const label = `E1_${kp.index}_${kp.kpId}`;
        await runScenario(label, async () => {
          const pathId = await ensureSubjectPathId(page, kp.subjectId, subjectToPathId);
          const route = `/learning/mastery/${encodeURIComponent(pathId)}/sessions/new?kc=${encodeURIComponent(kp.kpId)}&stage=${kp.stage}`;
          httpGuard.clear();
          await page.goto(liveUrl(route), { waitUntil: "domcontentloaded" });
          await waitForPageSettled(page, '[data-testid="step-scaffold-card"], [data-testid="mastery-question-card"], [data-testid="practice-session-header"]');
          if (E1_DIAGRAM_EXPAND_KPS.has(kp.kpId)) {
            await expandStepScaffoldDiagramIfCollapsed(page);
          }
          const padded = String(kp.index).padStart(2, "0");
          await recordShot(page, path.join(e1Dir, `e${padded}-${kp.kpId}.png`));
          await assertCleanKatexDom(page, label);
          await assertAxeContrastZeroViolations(page, label);
          await runRatchet(
            page,
            label,
            route,
            kp.subjectId === "h_chem" || kp.subjectId === "j_chem",
          );
          httpGuard.assertZeroErrors(label);
        });
      }
    });

    // All 9 naked-LaTeX KPs
    await withPage({ width: 1280, height: 800, theme: "light", language: "zh" }, async (page, httpGuard) => {
      for (const kp of NAKED_LATEX_KPS) {
        const label = `NakedLatex_${kp.index}_${kp.kpId}`;
        await runScenario(label, async () => {
          const pathId = await ensureSubjectPathId(page, kp.subjectId, subjectToPathId);
          const route = `/learning/mastery/${encodeURIComponent(pathId)}/sessions/new?kc=${encodeURIComponent(kp.kpId)}&stage=${kp.stage}`;
          httpGuard.clear();
          await page.goto(liveUrl(route), { waitUntil: "domcontentloaded" });
          await waitForPageSettled(
            page,
            kp.stage === "learn"
              ? '[data-testid="whiteboard-lecture-stage"]'
              : '[data-testid="step-scaffold-card"], [data-testid="mastery-question-card"], [data-testid="practice-session-header"]',
          );
          const padded = String(kp.index).padStart(2, "0");
          await recordShot(page, path.join(nakedDir, `nl${padded}-${kp.kpId}-${kp.stage}.png`));
          if (kp.stage === "learn") {
            await assertWhiteboardChartHeadingsWidth(page, label, 160);
          }
          await assertCleanKatexDom(page, label);
          await assertAxeContrastZeroViolations(page, label);
          await runRatchet(
            page,
            label,
            route,
            kp.subjectId === "h_chem" || kp.subjectId === "j_chem",
          );
          httpGuard.assertZeroErrors(label);
        });
      }
    });

    // Write structured ratchet baseline JSON & summary
    const baselineReport = {
      generatedAt: new Date().toISOString(),
      webBaseUrl: LIVE_BASE_URL,
      referenceBaselines: G0_RATCHET_REFERENCE_BASELINES,
      totals,
      perPage: perPageRatchet,
    };
    const baselineOutPath = path.join(SHOT_DIR, "g0-ratchet-baseline.json");
    fs.writeFileSync(baselineOutPath, JSON.stringify(baselineReport, null, 2), "utf8");

    const summaryOutPath = path.join(SHOT_DIR, "g0-gate-summary.json");
    fs.writeFileSync(
      summaryOutPath,
      JSON.stringify(
        {
          generatedAt: baselineReport.generatedAt,
          shotDir: SHOT_DIR,
          screenshotCount: screenshotsTaken.length,
          screenshots: screenshotsTaken,
          ratchetTotals: totals,
          hardGateFailureCount: hardGateFailures.length,
          hardGateFailures,
          scenarioStatuses,
        },
        null,
        2,
      ),
      "utf8",
    );

    if (RATCHET_BASELINE_FILE && fs.existsSync(RATCHET_BASELINE_FILE)) {
      const recorded = JSON.parse(fs.readFileSync(RATCHET_BASELINE_FILE, "utf8")) as {
        totals?: Partial<G0RatchetMetrics>;
      };
      assertRatchetWithinBaseline(totals, recorded.totals ?? null, "G0_Live_Ratchet");
    }
    assertRatchetZeroViolations(totals, "G0_Live_Ratchet_Zero");

    expect(
      hardGateFailures.map((f) => `[${f.scenario}] ${f.error}`),
      "G0 live hard-gate failures detected across scenarios",
    ).toEqual([]);
  });
});
