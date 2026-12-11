import { execFileSync, spawn, spawnSync, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";
import {
  assertAxeContrastZeroViolations,
  assertCleanKatexDom,
  assertComposerPetClearance,
  assertConicBothBranches,
  assertDarkSvgZeroPureBlackStroke,
  assertLabTangentAndLegend,
  assertRatchetZeroViolations,
  assertTopbarBreadcrumbNoOverlap,
  assertWhiteboardChartHeadingsWidth,
  attachUnexpectedHttpErrorGuard,
  collectRatchetMetrics,
  G0_RATCHET_REFERENCE_BASELINES,
  type G0RatchetMetrics,
  type HttpAllowlistRule,
} from "./g0-gates";

const CONFIGURED_WEB_URL = (
  process.env.G0_LIVE_BASE_URL ||
  process.env.WEB_BASE_URL ||
  ""
).trim();

const CONFIGURED_BACKEND_URL = (process.env.G0_BACKEND_URL || "").trim();

const ISOLATED_BACKEND_PORT = 18001;
const ISOLATED_FRONTEND_PORT = 13782;
const ISOLATED_BACKEND_URL = `http://127.0.0.1:${ISOLATED_BACKEND_PORT}`;
const ISOLATED_WEB_URL = `http://127.0.0.1:${ISOLATED_FRONTEND_PORT}`;

const DT_SRC_ROOT = path.resolve(__dirname, "../../..");

const DEFAULT_G1_SHOT_DIR = path.join(process.cwd(), "test-results", "g1_shots");

const SHOT_DIR = (process.env.G1_SHOT_DIR || DEFAULT_G1_SHOT_DIR).trim();

const DOMESTIC_SUBJECTS = [
  "j_math",
  "j_phys",
  "j_chem",
  "h_math",
  "h_phys",
  "h_chem",
  "h_bio",
  "u_calc",
  "u_linalg",
  "u_prob",
] as const;

const LIVE_HTTP_ALLOWLIST: HttpAllowlistRule[] = [
  /\/favicon\.ico(?:\?|$)/,
  /\/api\/settings\/(?:llm|providers)\/[^/]+\/probe(?:\?|$)/,
];

interface CoverageKcItem {
  kpId: string;
  subjectId: string;
  unitId: string;
  templateId: string | null;
  sceneId: string | null;
  nameZh: string;
}

interface CoveragePlan {
  templateCount: number;
  unitCount: number;
  unionKcs: CoverageKcItem[];
  subjectDarkSamples: CoverageKcItem[];
  e2AfterSamples: Array<CoverageKcItem & { e2Category: string; stage: "learn" | "practice" }>;
  conicKc: CoverageKcItem | null;
}

function assertSafeIsolatedUrls(webUrl: string, backendUrl: string): void {
  for (const [label, raw] of [
    ["WEB_BASE_URL/G0_LIVE_BASE_URL", webUrl],
    ["G0_BACKEND_URL", backendUrl],
  ] as const) {
    if (!raw) continue;
    const parsed = new URL(raw);
    if (parsed.port === "8001" || parsed.port === "3782") {
      throw new Error(
        `${label} targets forbidden live desktop port ${parsed.port} (${raw}). Use isolated ports 18001/13782 only.`,
      );
    }
  }
}

function resolvePythonBin(): string {
  const candidates = [
    path.join(DT_SRC_ROOT, ".venv", "Scripts", "python.exe"),
    path.join(DT_SRC_ROOT, ".venv", "bin", "python"),
  ];
  return candidates.find((p) => fs.existsSync(p)) ?? "python";
}

function loadCoveragePlan(): CoveragePlan {
  const pythonBin = resolvePythonBin();
  const pyCode = [
    "import json",
    "from pathlib import Path",
    "from deeptutor.learning.atlas.html_templates import KIT_V2_TEMPLATE_IDS",
    "atlas = Path('deeptutor/learning/atlas')",
    "units = sorted(atlas.glob('subjects/*/units/u*.json'))",
    "by_id = {}",
    "by_unit = {}",
    "tpl_to_kc = {}",
    "unit_to_kc = {}",
    "conic_kc = None",
    "for u in units:",
    "    subj = u.parts[-3]",
    "    uid = f'{subj}.{u.stem}'",
    "    data = json.loads(u.read_text(encoding='utf-8'))",
    "    kps = data.get('sub_kcs') or []",
    "    by_unit[uid] = []",
    "    for kp in kps:",
    "        kid = kp.get('sub_kc_id')",
    "        if not kid: continue",
    "        vb = kp.get('visualizer_binding') or {}",
    "        tid = vb.get('template_id')",
    "        sid = vb.get('scene_id')",
    "        item = {'kpId': kid, 'subjectId': subj, 'unitId': uid, 'templateId': tid, 'sceneId': sid, 'nameZh': kp.get('name_zh', '')}",
    "        by_id[kid] = item",
    "        by_unit[uid].append(item)",
    "        if uid not in unit_to_kc:",
    "            unit_to_kc[uid] = kid",
    "        if tid in KIT_V2_TEMPLATE_IDS:",
    "            if tid not in tpl_to_kc or (not sid and not vb.get('optional_upgrade_engine')):",
    "                if tid not in tpl_to_kc or tpl_to_kc[tid] in by_id and (by_id[tpl_to_kc[tid]]['sceneId'] is not None):",
    "                    tpl_to_kc[tid] = kid",
    "        if tid == 'hmath_conic_ecc_v1' and (conic_kc is None or (not sid and not vb.get('optional_upgrade_engine'))):",
    "            if conic_kc is None or conic_kc['sceneId'] is not None:",
    "                conic_kc = item",
    "for u in units:",
    "    subj = u.parts[-3]",
    "    uid = f'{subj}.{u.stem}'",
    "    for item in by_unit[uid]:",
    "        if item['templateId'] in KIT_V2_TEMPLATE_IDS:",
    "            unit_to_kc[uid] = item['kpId']",
    "            break",
    "union_ids = sorted(set(tpl_to_kc.values()) | set(unit_to_kc.values()))",
    "union_kcs = [by_id[k] for k in union_ids]",
    "subjects = ['j_math','j_phys','j_chem','h_math','h_phys','h_chem','h_bio','u_calc','u_linalg','u_prob']",
    "subj_dark = []",
    "for s in subjects:",
    "    pool = [it for it in union_kcs if it['subjectId'] == s]",
    "    if len(pool) < 2:",
    "        pool = [it for it in by_id.values() if it['subjectId'] == s]",
    "    subj_dark.extend(pool[:2])",
    "e2_specs = [",
    "    ('j_math.u08.t09.s1', 'concat_slicing', 'practice'),",
    "    ('h_chem.u02.t05.s1', 'min_max_stoich', 'practice'),",
    "    ('h_math.u09.t04.s2', 'derived_expr', 'practice'),",
    "    ('j_chem.u01.t01.s2', 'phys_chem_change', 'practice'),",
    "    ('h_chem.u04.t01.s3', 'gas_sequence', 'practice'),",
    "    ('h_phys.u13.t05.s1', 'sub_scaffold', 'practice'),",
    "    ('h_chem.u13.t07.s1', 'chem_typos_o2', 'practice'),",
    "    ('h_chem.u03.t08.s2', 'chem_typos_n2', 'practice'),",
    "    ('u_linalg.u01.t01.s1', 'unique_distractors', 'practice'),",
    "    ('h_bio.u07.t06.s2', 'scenario_and_learn', 'learn'),",
    "    ('h_chem.u04.t02.s1', 'h_chem_u04_h2so4', 'practice'),",
    "    ('j_chem.u08.t07.s1', 'j_chem_u08_salt_purify', 'practice'),",
    "    ('h_math.u10.t01.s1', 'h_math_u10_slope_aspect', 'practice'),",
    "    ('h_math.u12.t01.s1', 'h_math_u12_induction', 'practice'),",
    "    ('j_phys.u03.t01.s1', 'j_phys_u03_melting_thermal', 'practice'),",
    "    ('j_phys.u09.t06.s1', 'j_phys_u09_4stroke_thermal', 'practice'),",
    "    ('h_chem.u09.t01.s1', 'h_chem_u09_spatial3d', 'practice'),",
    "    ('h_chem.u10.t01.s1', 'h_chem_u10_crystal', 'practice'),",
    "]",
    "e2_samples = []",
    "for kid, cat, st in e2_specs:",
    "    if kid in by_id:",
    "        row = dict(by_id[kid])",
    "        row['e2Category'] = cat",
    "        row['stage'] = st",
    "        e2_samples.append(row)",
    "print(json.dumps({",
    "    'templateCount': len(tpl_to_kc),",
    "    'unitCount': len(unit_to_kc),",
    "    'unionKcs': union_kcs,",
    "    'subjectDarkSamples': subj_dark,",
    "    'e2AfterSamples': e2_samples,",
    "    'conicKc': conic_kc,",
    "}, ensure_ascii=True))",
  ].join("\n");

  const raw = execFileSync(pythonBin, ["-c", pyCode], {
    cwd: DT_SRC_ROOT,
    env: {
      ...process.env,
      PYTHONPATH: DT_SRC_ROOT,
      PYTHONIOENCODING: "utf-8",
    },
    encoding: "utf8",
    maxBuffer: 16 * 1024 * 1024,
  });
  return JSON.parse(raw) as CoveragePlan;
}

async function waitForHttpReady(
  url: string,
  timeoutMs: number,
  label: string,
): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  let lastError = "";
  while (Date.now() < deadline) {
    try {
      const res = await fetch(url);
      if (res.ok) return;
      lastError = `HTTP ${res.status}`;
    } catch (err) {
      lastError = err instanceof Error ? err.message : String(err);
    }
    await new Promise((r) => setTimeout(r, 400));
  }
  throw new Error(`${label} did not become ready at ${url} within ${timeoutMs}ms (${lastError})`);
}

function killProcessTree(proc: ChildProcess | null): void {
  if (!proc || proc.pid === undefined) return;
  try {
    if (process.platform === "win32") {
      spawnSync("taskkill", ["/T", "/F", "/PID", String(proc.pid)], {
        stdio: "ignore",
      });
    } else {
      proc.kill("SIGKILL");
    }
  } catch {
    // Best-effort cleanup
  }
}

interface IsolatedServerHandle {
  webUrl: string;
  backendUrl: string;
  cleanup: () => void;
}

async function ensureIsolatedServers(): Promise<IsolatedServerHandle> {
  if (process.env.G1_EXTERNAL_SERVERS === "1" && CONFIGURED_WEB_URL) {
    const backendUrl = CONFIGURED_BACKEND_URL || ISOLATED_BACKEND_URL;
    assertSafeIsolatedUrls(CONFIGURED_WEB_URL, backendUrl);
    return {
      webUrl: CONFIGURED_WEB_URL,
      backendUrl,
      cleanup: () => {},
    };
  }

  assertSafeIsolatedUrls(ISOLATED_WEB_URL, ISOLATED_BACKEND_URL);

  const tempHome = fs.mkdtempSync(path.join(os.tmpdir(), "lucern-g1-cov-"));
  const tempDataDir = path.join(tempHome, "data");
  fs.mkdirSync(tempDataDir, { recursive: true });

  const pythonBin = resolvePythonBin();
  const standaloneServer = path.join(
    DT_SRC_ROOT,
    "web",
    ".next",
    "standalone",
    "server.js",
  );
  if (!fs.existsSync(standaloneServer)) {
    throw new Error(`Next standalone server not found: ${standaloneServer}`);
  }

  const sharedEnv: NodeJS.ProcessEnv = {
    ...process.env,
    DEEPTUTOR_HOME: tempHome,
    DEEPTUTOR_DATA_DIR: tempDataDir,
    DEEPTUTOR_BIND_HOST: "127.0.0.1",
    BACKEND_PORT: String(ISOLATED_BACKEND_PORT),
    FRONTEND_PORT: String(ISOLATED_FRONTEND_PORT),
    DEEPTUTOR_API_BASE_URL: ISOLATED_BACKEND_URL,
    NEXT_PUBLIC_API_BASE: ISOLATED_BACKEND_URL,
    DEEPTUTOR_AUTH_ENABLED: "false",
    NEXT_PUBLIC_AUTH_ENABLED: "false",
    PYTHONPATH: DT_SRC_ROOT,
  };

  let backendProc: ChildProcess | null = null;
  let webProc: ChildProcess | null = null;

  const cleanup = () => {
    killProcessTree(webProc);
    killProcessTree(backendProc);
    webProc = null;
    backendProc = null;
    try {
      fs.rmSync(tempHome, { recursive: true, force: true });
    } catch {
      // Best-effort temp cleanup
    }
  };

  try {
    backendProc = spawn(pythonBin, ["-m", "deeptutor.api.main"], {
      cwd: DT_SRC_ROOT,
      env: sharedEnv,
      stdio: "pipe",
    });

    await waitForHttpReady(
      `${ISOLATED_BACKEND_URL}/health/ready`,
      60_000,
      "Isolated FastAPI backend",
    );

    webProc = spawn(process.execPath, [standaloneServer], {
      cwd: path.dirname(standaloneServer),
      env: {
        ...sharedEnv,
        PORT: String(ISOLATED_FRONTEND_PORT),
        HOSTNAME: "127.0.0.1",
      },
      stdio: "pipe",
    });

    await waitForHttpReady(
      `${ISOLATED_WEB_URL}/login`,
      45_000,
      "Isolated Next.js standalone server",
    );

    return {
      webUrl: ISOLATED_WEB_URL,
      backendUrl: ISOLATED_BACKEND_URL,
      cleanup,
    };
  } catch (err) {
    cleanup();
    throw err;
  }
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
      } else if (wizardDismissed === true) {
        localStorage.setItem("deeptutor-onboarding-dismissed", "1");
      }
    },
    prefs,
  );
}

async function dismissOnboardingIfVisible(page: Page): Promise<void> {
  const wizard = page.getByTestId("first-run-model-wizard");
  if ((await wizard.count()) > 0 && (await wizard.first().isVisible())) {
    const closeBtn = wizard
      .first()
      .locator('[data-testid="wizard-close-btn"], button:has-text("Close"), button:has-text("关闭"), button:has-text("跳过"), button:has-text("稍后")')
      .first();
    if ((await closeBtn.count()) > 0) {
      await closeBtn.click();
      await wizard.first().waitFor({ state: "detached", timeout: 5_000 }).catch(() => {});
      await page.waitForTimeout(300);
    }
  }
}

async function waitForPageSettled(
  page: Page,
  waitSelector?: string,
  extraMs = 150,
): Promise<void> {
  if (waitSelector) {
    await page
      .locator(waitSelector)
      .first()
      .waitFor({ state: "visible", timeout: 12_000 })
      .catch(() => {});
  } else {
    await page.waitForLoadState("load", { timeout: 4_000 }).catch(() => {});
  }
  await page.waitForTimeout(extraMs);
}

async function waitForEmbeddedDiagramsSettled(page: Page): Promise<void> {
  const deadline = Date.now() + 1400;
  while (Date.now() < deadline) {
    const frames = page.frames().filter((f) => f !== page.mainFrame() && !f.isDetached());
    if (frames.length === 0) {
      await page.waitForTimeout(80);
      const retryFrames = page.frames().filter((f) => f !== page.mainFrame() && !f.isDetached());
      if (retryFrames.length === 0) break;
    }
    let allReady = true;
    for (const f of frames) {
      try {
        const hasSvg = await f.evaluate(() => {
          const svg = document.querySelector("svg");
          if (!svg) return document.body ? document.body.innerText.trim().length > 0 : false;
          const r = svg.getBoundingClientRect();
          return r.width > 0 && r.height > 0;
        });
        if (!hasSvg) {
          allReady = false;
          break;
        }
      } catch {
        allReady = false;
        break;
      }
    }
    if (allReady) break;
    await page.waitForTimeout(80);
  }
}

async function expandStepScaffoldDiagramIfCollapsed(page: Page): Promise<void> {
  const toggle = page.getByTestId("step-scaffold-diagram-toggle").first();
  if ((await toggle.count()) > 0 && (await toggle.isVisible())) {
    const expanded = await toggle.getAttribute("aria-expanded");
    if (expanded !== "true") {
      await toggle.click();
      await page.waitForTimeout(300);
    }
    await waitForEmbeddedDiagramsSettled(page);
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
      await page.waitForTimeout(300);
    }
    await waitForEmbeddedDiagramsSettled(page);
  }
}

async function ensureSubjectPathId(
  page: Page,
  webUrl: string,
  subjectId: string,
  cache: Map<string, string>,
): Promise<string> {
  const cached = cache.get(subjectId);
  if (cached) return cached;

  const listRes = await page.request.get(
    new URL("/api/mastery-paths/topics", webUrl).toString(),
  );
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
    new URL("/api/mastery-paths/stem-atlas/placement/commit", webUrl).toString(),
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
    `Failed to initialize STEM subject ${subjectId} (${commitRes.status()})`,
  ).toBe(true);
  const payload = (await commitRes.json()) as { path_id?: string };
  expect(payload.path_id, `Missing path_id for ${subjectId}`).toBeTruthy();
  cache.set(subjectId, payload.path_id!);
  return payload.path_id!;
}

function addRatchetTotals(acc: G0RatchetMetrics, delta: G0RatchetMetrics): void {
  (Object.keys(acc) as Array<keyof G0RatchetMetrics>).forEach((k) => {
    acc[k] += delta[k];
  });
}

test.describe("G1_CoverageDriven_Acceptance_And_Ratchet_Baseline", () => {
  test.describe.configure({ mode: "serial" });

  test("runs full 100-template + 121-unit coverage (learn+practice), Dark/1024 samples, E2 after, ComposerPet, Lab/Conic, R2.6, and emits Phase 1 ratchet baseline", async ({
    browser,
  }) => {
    test.setTimeout(1_800_000);
    const plan = loadCoveragePlan();
    expect(plan.templateCount).toBe(100);
    expect(plan.unitCount).toBe(121);

    const servers = await ensureIsolatedServers();
    const webUrl = servers.webUrl;
    const liveUrl = (routePath: string) => new URL(routePath, webUrl).toString();

    const learnDir = path.join(SHOT_DIR, "coverage_learn");
    const practiceDir = path.join(SHOT_DIR, "coverage_practice");
    const darkSubjDir = path.join(SHOT_DIR, "subject_dark");
    const e2Dir = path.join(SHOT_DIR, "e2_after");
    const petDir = path.join(SHOT_DIR, "composer_pet");
    const labConicR26Dir = path.join(SHOT_DIR, "lab_conic_r26");
    for (const d of [learnDir, practiceDir, darkSubjDir, e2Dir, petDir, labConicR26Dir]) {
      fs.mkdirSync(d, { recursive: true });
    }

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
    const screenshotsTaken: Array<{ id: string; group: string; path: string }> = [];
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

    const recordShot = async (page: Page, group: string, id: string, targetPath: string) => {
      await page.screenshot({ path: targetPath, fullPage: false });
      screenshotsTaken.push({ id, group, path: targetPath });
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

    const withPage = async (
      opts: {
        width: number;
        height: number;
        theme: "light" | "dark";
        language: "zh" | "en";
        wizardDismissed?: boolean;
        reducedMotion?: "reduce" | "no-preference";
      },
      fn: (page: Page, httpGuard: ReturnType<typeof attachUnexpectedHttpErrorGuard>) => Promise<void>,
    ) => {
      const ctx = await browser.newContext({
        viewport: { width: opts.width, height: opts.height },
        reducedMotion: opts.reducedMotion ?? "no-preference",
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

    try {
      // Seed all 10 domestic subjects up front
      await withPage({ width: 1280, height: 800, theme: "light", language: "zh" }, async (page) => {
        for (const subj of DOMESTIC_SUBJECTS) {
          await ensureSubjectPathId(page, webUrl, subj, subjectToPathId);
        }
      });

      // 1. Coverage-driven union of 100 templates + 121 units in BOTH stage=learn AND stage=practice
      await withPage({ width: 1280, height: 800, theme: "light", language: "zh" }, async (page, httpGuard) => {
        for (let idx = 0; idx < plan.unionKcs.length; idx += 1) {
          const kc = plan.unionKcs[idx];
          const pathId = await ensureSubjectPathId(page, webUrl, kc.subjectId, subjectToPathId);
          const isChem = kc.subjectId === "h_chem" || kc.subjectId === "j_chem";
          const padded = String(idx + 1).padStart(3, "0");

          // stage=learn (whiteboard lecture)
          const learnLabel = `CovLearn_${padded}_${kc.kpId}`;
          await runScenario(learnLabel, async () => {
            const route = `/learning/mastery/${encodeURIComponent(pathId)}/sessions/new?kc=${encodeURIComponent(kc.kpId)}&stage=learn`;
            httpGuard.clear();
            await page.goto(liveUrl(route), { waitUntil: "domcontentloaded" });
            await waitForPageSettled(page, '[data-testid="whiteboard-lecture-stage"]', 200);
            await waitForEmbeddedDiagramsSettled(page);
            await recordShot(page, "coverage_learn", learnLabel, path.join(learnDir, `cl-${padded}-${kc.kpId}.png`));
            await assertWhiteboardChartHeadingsWidth(page, learnLabel, 160);
            await assertCleanKatexDom(page, learnLabel);
            await runRatchet(page, learnLabel, route, isChem);
            httpGuard.assertZeroErrors(learnLabel);
          });

          // stage=practice (step scaffold + expanded interactive diagram)
          const pracLabel = `CovPractice_${padded}_${kc.kpId}`;
          await runScenario(pracLabel, async () => {
            const route = `/learning/mastery/${encodeURIComponent(pathId)}/sessions/new?kc=${encodeURIComponent(kc.kpId)}&stage=practice`;
            httpGuard.clear();
            await page.goto(liveUrl(route), { waitUntil: "domcontentloaded" });
            await waitForPageSettled(page, '[data-testid="step-scaffold-card"], [data-testid="mastery-question-card"], [data-testid="practice-session-header"]', 200);
            await expandStepScaffoldDiagramIfCollapsed(page);
            await recordShot(page, "coverage_practice", pracLabel, path.join(practiceDir, `cp-${padded}-${kc.kpId}.png`));
            await assertCleanKatexDom(page, pracLabel);
            await runRatchet(page, pracLabel, route, isChem);
            httpGuard.assertZeroErrors(pracLabel);
          });
        }
      });

      // 2. Per-subject Dark & narrow samples: 2 KCs x 10 subjects in Dark 1280x800 AND Dark 1024x768
      for (const vp of [
        { name: "1280x800", width: 1280, height: 800, checkAxe: true },
        { name: "1024x768", width: 1024, height: 768, checkAxe: false },
      ] as const) {
        await withPage({ width: vp.width, height: vp.height, theme: "dark", language: "zh" }, async (page, httpGuard) => {
          for (let i = 0; i < plan.subjectDarkSamples.length; i += 1) {
            const kc = plan.subjectDarkSamples[i];
            const pathId = await ensureSubjectPathId(page, webUrl, kc.subjectId, subjectToPathId);
            const isChem = kc.subjectId === "h_chem" || kc.subjectId === "j_chem";
            const label = `Dark_${vp.name}_${kc.kpId}`;
            await runScenario(label, async () => {
              const route = `/learning/mastery/${encodeURIComponent(pathId)}/sessions/new?kc=${encodeURIComponent(kc.kpId)}&stage=practice`;
              httpGuard.clear();
              await page.goto(liveUrl(route), { waitUntil: "domcontentloaded" });
              await waitForPageSettled(page, '[data-testid="step-scaffold-card"], [data-testid="mastery-question-card"], [data-testid="practice-session-header"]', 200);
              await expandStepScaffoldDiagramIfCollapsed(page);
              await recordShot(
                page,
                `subject_dark_${vp.name}`,
                label,
                path.join(darkSubjDir, `dark-${vp.name}-${kc.kpId}.png`),
              );
              await assertTopbarBreadcrumbNoOverlap(page, label);
              await assertCleanKatexDom(page, label);
              await assertDarkSvgZeroPureBlackStroke(page, label);
              if (vp.checkAxe) {
                await assertAxeContrastZeroViolations(page, label);
              }
              await runRatchet(page, label, route, isChem);
              httpGuard.assertZeroErrors(label);
            });
          }
        });
      }

      // 3. E2 Checklist After samples
      await withPage({ width: 1280, height: 800, theme: "light", language: "zh" }, async (page, httpGuard) => {
        for (let i = 0; i < plan.e2AfterSamples.length; i += 1) {
          const item = plan.e2AfterSamples[i];
          const pathId = await ensureSubjectPathId(page, webUrl, item.subjectId, subjectToPathId);
          const isChem = item.subjectId === "h_chem" || item.subjectId === "j_chem";
          const padded = String(i + 1).padStart(2, "0");
          const label = `E2After_${padded}_${item.e2Category}_${item.kpId}`;
          await runScenario(label, async () => {
            const route = `/learning/mastery/${encodeURIComponent(pathId)}/sessions/new?kc=${encodeURIComponent(item.kpId)}&stage=${item.stage}`;
            httpGuard.clear();
            await page.goto(liveUrl(route), { waitUntil: "domcontentloaded" });
            await waitForPageSettled(
              page,
              item.stage === "learn"
                ? '[data-testid="whiteboard-lecture-stage"]'
                : '[data-testid="step-scaffold-card"], [data-testid="mastery-question-card"], [data-testid="practice-session-header"]',
              250,
            );
            if (item.stage === "practice") {
              await expandStepScaffoldDiagramIfCollapsed(page);
            } else {
              await waitForEmbeddedDiagramsSettled(page);
            }
            await recordShot(
              page,
              "e2_after",
              label,
              path.join(e2Dir, `e2-${padded}-${item.e2Category}-${item.kpId}.png`),
            );
            await assertCleanKatexDom(page, label);
            await assertAxeContrastZeroViolations(page, label);
            await runRatchet(page, label, route, isChem);
            httpGuard.assertZeroErrors(label);
          });
        }
      });

      // 4. ComposerPet matrix across 1440x900, 1280x800, 1024x768 (Light+Dark) + reduced-motion
      const petCases: Array<{
        id: string;
        width: number;
        height: number;
        theme: "light" | "dark";
        reducedMotion: "reduce" | "no-preference";
      }> = [
        { id: "pet-1440-light", width: 1440, height: 900, theme: "light", reducedMotion: "no-preference" },
        { id: "pet-1440-dark", width: 1440, height: 900, theme: "dark", reducedMotion: "no-preference" },
        { id: "pet-1280-light", width: 1280, height: 800, theme: "light", reducedMotion: "no-preference" },
        { id: "pet-1280-dark", width: 1280, height: 800, theme: "dark", reducedMotion: "no-preference" },
        { id: "pet-1024-light", width: 1024, height: 768, theme: "light", reducedMotion: "no-preference" },
        { id: "pet-1024-dark", width: 1024, height: 768, theme: "dark", reducedMotion: "no-preference" },
        { id: "pet-1280-reduced-motion", width: 1280, height: 800, theme: "light", reducedMotion: "reduce" },
      ];
      for (const pc of petCases) {
        await runScenario(`ComposerPet_${pc.id}`, () =>
          withPage(
            {
              width: pc.width,
              height: pc.height,
              theme: pc.theme,
              language: "zh",
              reducedMotion: pc.reducedMotion,
            },
            async (page, httpGuard) => {
              await page.goto(liveUrl("/chat"), { waitUntil: "domcontentloaded" });
              await page.waitForLoadState("networkidle", { timeout: 6_000 }).catch(() => {});
              for (let attempt = 0; attempt < 8; attempt += 1) {
                await dismissOnboardingIfVisible(page);
                const wizardVisible = await page
                  .getByTestId("first-run-model-wizard")
                  .first()
                  .isVisible()
                  .catch(() => false);
                const perchVisible = await page
                  .locator("[data-composer-pet-perch]")
                  .first()
                  .isVisible()
                  .catch(() => false);
                const composerVisible = await page
                  .locator(".dt-composer-surface")
                  .first()
                  .isVisible()
                  .catch(() => false);
                if (!wizardVisible && perchVisible && composerVisible) {
                  await page.waitForTimeout(250);
                  const reappeared = await page
                    .getByTestId("first-run-model-wizard")
                    .first()
                    .isVisible()
                    .catch(() => false);
                  if (!reappeared) break;
                }
                await page.waitForTimeout(300);
              }
              await recordShot(page, "composer_pet", pc.id, path.join(petDir, `${pc.id}.png`));
              await assertComposerPetClearance(page, {
                contextLabel: `ComposerPet_${pc.id}`,
                reducedMotion: pc.reducedMotion === "reduce",
              });
              await assertCleanKatexDom(page, `ComposerPet_${pc.id}`);
              await assertAxeContrastZeroViolations(page, `ComposerPet_${pc.id}`);
              if (pc.theme === "dark") {
                await assertDarkSvgZeroPureBlackStroke(page, `ComposerPet_${pc.id}`);
              }
              httpGuard.assertZeroErrors(`ComposerPet_${pc.id}`);
            },
          ),
        );
      }

      // 5. Lab auto-framing + tangent containment (Light & Dark, multiple presets)
      for (const theme of ["light", "dark"] as const) {
        await runScenario(`Lab_AutoFrame_${theme}`, () =>
          withPage({ width: 1280, height: 800, theme, language: "zh" }, async (page, httpGuard) => {
            await page.goto(liveUrl("/learning/lab"), { waitUntil: "domcontentloaded" });
            await waitForPageSettled(page, '[data-testid="interactive-math-lab"]', 350);
            await recordShot(
              page,
              "lab_conic_r26",
              `lab-default-${theme}`,
              path.join(labConicR26Dir, `lab-default-${theme}.png`),
            );

            // Check 1280x800 slider fold budget on default tangent preset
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
            expect(sliderCheck.totalVisible).toBeGreaterThan(0);
            expect(sliderCheck.withinFoldCount).toBeGreaterThan(0);

            await assertLabTangentAndLegend(page, `Lab_Default_${theme}`, {
              requireHandle: true,
            });
            await assertCleanKatexDom(page, `Lab_Default_${theme}`);
            await assertAxeContrastZeroViolations(page, `Lab_Default_${theme}`);
            if (theme === "dark") {
              await assertDarkSvgZeroPureBlackStroke(page, `Lab_Default_${theme}`);
            }
            await runRatchet(page, `Lab_Default_${theme}`, "/learning/lab", false);

            // Test switching presets inside MathLabMode & checking tangent/legend
            const tabs = page.locator('[data-testid="lab-mode-math"] [role="tablist"] [role="tab"]');
            const tabCount = await tabs.count();
            for (let ti = 1; ti < Math.min(tabCount, 4); ti += 1) {
              await tabs.nth(ti).click();
              await page.waitForTimeout(250);
              await recordShot(
                page,
                "lab_conic_r26",
                `lab-preset-${ti}-${theme}`,
                path.join(labConicR26Dir, `lab-preset-${ti}-${theme}.png`),
              );
              await assertLabTangentAndLegend(page, `Lab_Preset_${ti}_${theme}`);
              if (theme === "dark") {
                await assertDarkSvgZeroPureBlackStroke(page, `Lab_Preset_${ti}_${theme}`);
              }
            }
            httpGuard.assertZeroErrors(`Lab_AutoFrame_${theme}`);
          }),
        );
      }

      // 6. Conic hmath_conic_ecc_v1 (e=1 parabola & e=1.4 hyperbola both branches)
      if (plan.conicKc) {
        const conicKc = plan.conicKc;
        await runScenario(`Conic_BothBranches_${conicKc.kpId}`, () =>
          withPage({ width: 1280, height: 800, theme: "light", language: "zh" }, async (page, httpGuard) => {
            const pathId = await ensureSubjectPathId(page, webUrl, conicKc.subjectId, subjectToPathId);
            const route = `/learning/mastery/${encodeURIComponent(pathId)}/sessions/new?kc=${encodeURIComponent(conicKc.kpId)}&stage=practice`;
            await page.goto(liveUrl(route), { waitUntil: "domcontentloaded" });
            await waitForPageSettled(page, '[data-testid="step-scaffold-card"], [data-testid="mastery-question-card"], [data-testid="practice-session-header"]', 250);
            await expandStepScaffoldDiagramIfCollapsed(page);
            await assertConicBothBranches(page, `Conic_${conicKc.kpId}`);
            await recordShot(
              page,
              "lab_conic_r26",
              "conic-hyperbola-e14",
              path.join(labConicR26Dir, "conic-hyperbola-e14.png"),
            );
            httpGuard.assertZeroErrors(`Conic_BothBranches_${conicKc.kpId}`);
          }),
        );
      }

      // 7. R2.6 Checks:
      // 7a: /learning single primary button
      await runScenario("R2_6_Learning_Single_Primary_CTA", () =>
        withPage({ width: 1280, height: 800, theme: "light", language: "zh" }, async (page, httpGuard) => {
          await page.goto(liveUrl("/learning"), { waitUntil: "domcontentloaded" });
          await waitForPageSettled(
            page,
            '[data-testid="learning-workspace-subbar"]',
            200,
          );
          await page
            .locator('[aria-busy="true"]')
            .first()
            .waitFor({ state: "detached", timeout: 12_000 })
            .catch(() => {});
          await page
            .locator("main section[aria-label]")
            .first()
            .waitFor({ state: "visible", timeout: 10_000 })
            .catch(() => {});
          await page.waitForTimeout(300);
          await recordShot(
            page,
            "lab_conic_r26",
            "r26-learning-overview",
            path.join(labConicR26Dir, "r26-learning-overview.png"),
          );
          const primaryCount = await page.evaluate(() => {
            const main = document.querySelector("main") ?? document.body;
            const rootBg = getComputedStyle(document.documentElement)
              .getPropertyValue("--primary")
              .trim();
            const ctx = document.createElement("canvas").getContext("2d");
            if (!ctx || !rootBg) return 0;
            ctx.fillStyle = rootBg;
            const targetRgb = ctx.fillStyle;
            const buttons = [...main.querySelectorAll<HTMLElement>("button, a")].filter((el) => {
              const cs = getComputedStyle(el);
              if (cs.display === "none" || cs.visibility === "hidden") return false;
              const r = el.getBoundingClientRect();
              if (r.width <= 0 || r.height <= 0) return false;
              ctx.fillStyle = "rgba(0,0,0,0)";
              ctx.fillStyle = cs.backgroundColor;
              return ctx.fillStyle === targetRgb;
            });
            return buttons.length;
          });
          expect(
            primaryCount,
            "/learning overview must render at most 1 solid primary button",
          ).toBeLessThanOrEqual(1);
          await assertCleanKatexDom(page, "R2_6_Learning");
          await assertAxeContrastZeroViolations(page, "R2_6_Learning");
          httpGuard.assertZeroErrors("R2_6_Learning");
        }),
      );

      // 7b: /notebooks?tab=wiki no empty bordered toolbar under Wiki title
      await runScenario("R2_6_Wiki_No_Empty_Toolbar", () =>
        withPage({ width: 1280, height: 800, theme: "light", language: "zh" }, async (page, httpGuard) => {
          await page.goto(liveUrl("/notebooks?tab=wiki"), { waitUntil: "domcontentloaded" });
          await waitForPageSettled(page, '[data-testid="notebooks-tab-wiki"]', 200);
          await page
            .locator('[data-testid="wiki-console-skeleton"]')
            .first()
            .waitFor({ state: "detached", timeout: 12_000 })
            .catch(() => {});
          await page
            .locator('[data-testid="wiki-index-overview"], [data-testid="wiki-page-viewer"]')
            .first()
            .waitFor({ state: "visible", timeout: 12_000 })
            .catch(() => {});
          await page.waitForTimeout(300);
          await recordShot(
            page,
            "lab_conic_r26",
            "r26-notebooks-wiki",
            path.join(labConicR26Dir, "r26-notebooks-wiki.png"),
          );
          const emptyToolbars = await page.evaluate(() => {
            const main = document.querySelector("main") ?? document.body;
            const bad: string[] = [];
            for (const el of main.querySelectorAll<HTMLElement>("div, header, section")) {
              const cs = getComputedStyle(el);
              if (cs.display === "none" || cs.visibility === "hidden") continue;
              const r = el.getBoundingClientRect();
              if (r.width < 120 || r.height < 12 || r.height > 80) continue;
              const hasBorder =
                Number.parseFloat(cs.borderTopWidth) > 0 ||
                Number.parseFloat(cs.borderBottomWidth) > 0 ||
                Number.parseFloat(cs.borderLeftWidth) > 0;
              if (!hasBorder) continue;
              const hasText = (el.innerText || "").trim().length > 0;
              const hasControls = el.querySelector("button, a, input, svg") !== null;
              if (!hasText && !hasControls) {
                bad.push(`${el.tagName.toLowerCase()}.${el.className.slice(0, 40)} (${Math.round(r.width)}x${Math.round(r.height)})`);
              }
            }
            return bad;
          });
          expect(emptyToolbars, "/notebooks?tab=wiki has empty bordered toolbar container").toEqual([]);
          await assertCleanKatexDom(page, "R2_6_Wiki");
          httpGuard.assertZeroErrors("R2_6_Wiki");
        }),
      );

      // 7c: Placement modal hydration readiness
      await runScenario("R2_6_Placement_Hydration", () =>
        withPage({ width: 1280, height: 800, theme: "light", language: "zh" }, async (page, httpGuard) => {
          const mathPathId = subjectToPathId.get("h_math")!;
          await page.goto(liveUrl(`/learning/mastery/${encodeURIComponent(mathPathId)}`), {
            waitUntil: "domcontentloaded",
          });
          await waitForPageSettled(page, '[data-testid="mastery-fast-track-btn"]', 350);
          const btn = page.getByTestId("mastery-fast-track-btn").first();
          await expect(btn).toBeEnabled({ timeout: 10_000 });
          await btn.click();
          await page.waitForTimeout(300);
          await recordShot(
            page,
            "lab_conic_r26",
            "r26-placement-modal",
            path.join(labConicR26Dir, "r26-placement-modal.png"),
          );
          await assertCleanKatexDom(page, "R2_6_Placement_Hydration");
          httpGuard.assertZeroErrors("R2_6_Placement_Hydration");
        }),
      );

      // Write Phase 1 ratchet baseline & summary JSONs
      const baselineReport = {
        generatedAt: new Date().toISOString(),
        phase: "phase2_ratchet_zero_gate",
        webBaseUrl: webUrl,
        coverage: {
          templatesCovered: plan.templateCount,
          unitsCovered: plan.unitCount,
          unionKcs: plan.unionKcs.length,
          darkSubjectSamples: plan.subjectDarkSamples.length * 2,
          e2AfterSamples: plan.e2AfterSamples.length,
          totalScreenshots: screenshotsTaken.length,
        },
        referenceBaselines: G0_RATCHET_REFERENCE_BASELINES,
        totals,
        perPage: perPageRatchet,
      };
      fs.writeFileSync(
        path.join(SHOT_DIR, "g1-ratchet-baseline.json"),
        JSON.stringify(baselineReport, null, 2),
        "utf8",
      );

      fs.writeFileSync(
        path.join(SHOT_DIR, "g1-gate-summary.json"),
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

      assertRatchetZeroViolations(totals, "G1_Coverage_Ratchet_Zero");

      expect(
        hardGateFailures.map((f) => `[${f.scenario}] ${f.error}`),
        "G1 live hard-gate failures detected across coverage scenarios",
      ).toEqual([]);
    } finally {
      servers.cleanup();
    }
  });
});
