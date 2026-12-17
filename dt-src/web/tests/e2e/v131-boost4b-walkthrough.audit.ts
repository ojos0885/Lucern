import fs from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

const SCREENSHOT_DIR =
  process.env.BOOST4B_SCREENSHOT_DIR ||
  path.resolve(process.cwd(), "test-results", "boost4b-screenshots");

fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });

async function saveShot(page: Page, filename: string) {
  await page.screenshot({
    path: path.join(SCREENSHOT_DIR, filename),
    fullPage: false,
  });
}

async function assertZeroHorizontalOverflow(page: Page, label: string) {
  const overflow = await page.evaluate(() => {
    return document.documentElement.scrollWidth - document.documentElement.clientWidth;
  });
  expect(overflow, `${label} horizontal overflow`).toBeLessThanOrEqual(2);
}

test.describe("Lucern v1.3.1 Boost #4B — 4-Persona Real Walkthrough & Screenshot Audit", () => {
  test.setTimeout(180_000);

  test("Persona 1 (Cold-Start Freshman): 0 silent clipboard reads, clean topbar, 5+2 rail, 1-click sample pack to reader", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.addInitScript(() => {
      try {
        localStorage.setItem("deeptutor-language", "zh");
        localStorage.setItem("deeptutor-theme", "light");
      } catch {
        // Sandboxed iframes without allow-same-origin intentionally forbid localStorage
      }
      (window as unknown as Record<string, unknown>).__clipboardReadCount = 0;
      const clipboardMock = {
        readText: async () => {
          (window as unknown as Record<string, number>).__clipboardReadCount += 1;
          return "sk-secret-key-must-never-be-sniffed-1234567890";
        },
        writeText: async () => {},
      };
      try {
        Object.defineProperty(navigator, "clipboard", {
          configurable: true,
          value: clipboardMock,
        });
      } catch {
        // Fallback when clipboard is non-configurable
      }
    });

    const badResponses: string[] = [];
    const pageErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));
    page.on("response", (res) => {
      if (res.status() === 404 && !res.url().includes("favicon")) {
        badResponses.push(`${res.status()} ${res.url()}`);
      }
    });

    await page.goto("/chat", { waitUntil: "domcontentloaded" });
    // Cold-start zero-key Home renders OnboardingLaunchpad; wait for it to mount BEFORE testing clipboard privacy & taking shot!
    const homeSampleBtn = page.getByTestId("wizard-sample-install-stem");
    await expect(homeSampleBtn).toBeVisible({ timeout: 20_000 });
    await page.waitForTimeout(400);

    // Simulate focus & visibilitychange while OnboardingLaunchpad IS mounted — privacy redline: 0 silent clipboard reads!
    await page.evaluate(() => {
      window.dispatchEvent(new Event("focus"));
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await page.waitForTimeout(400);
    const clipboardReads = await page.evaluate(
      () => (window as unknown as Record<string, number>).__clipboardReadCount ?? 0,
    );
    expect(clipboardReads, "silent clipboard API reads").toBe(0);

    // Clean topbar: 0 hardcoded feedback trigger
    await expect(page.getByTestId("studio-feedback-trigger")).toHaveCount(0);

    await assertZeroHorizontalOverflow(page, "Persona 1 /chat 1440x900");
    await saveShot(page, "01-persona1-home-1440x900.png");

    // Home -> learning reader in <= 2 real clicks:
    // Click 1: Pick STEM sample micro-lesson directly from Home OnboardingLaunchpad
    await homeSampleBtn.click();
    // Click 2: Open installed sample workbook straight into native PDF reader
    const openReaderBtn = page.getByTestId("wizard-sample-open-reader");
    await expect(openReaderBtn).toBeVisible({ timeout: 25_000 });
    await openReaderBtn.click();
    await page.waitForURL(/\/learning\/reading\/(?!materials(?:[/?#]|$))[^/?#]+/, {
      timeout: 30_000,
    });
    await expect(page.getByTestId("sample-experience-showcase")).toBeVisible({ timeout: 20_000 });

    // Iron lock: Primary nav rail === 5 links & zero hardcoded feedback trigger on workspace shell
    const railNav = page
      .locator('aside nav[aria-label="主要栏目"], aside nav[aria-label*="Categories"], aside nav')
      .first();
    await expect(railNav).toBeVisible({ timeout: 15_000 });
    await expect(railNav.locator("a")).toHaveCount(5);
    await expect(page.getByTestId("studio-feedback-trigger")).toHaveCount(0);

    await page.waitForTimeout(600);
    await assertZeroHorizontalOverflow(page, "Persona 1 1-click sample reader");
    await saveShot(page, "01b-persona1-sample-reader-1440x900.png");

    // PDF -> Isomorphic Variant (同源变式) <= 3 clicks!
    // Stub isomorphic-variant API in case no live LLM key is configured in local test env
    await page.route("**/api/question-notebook/practice/entries/*/isomorphic-variant*", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          status: "ready",
          variant_id: "var-boost4b-bayes-1",
          question_mode: "choice",
          assessment_modality: "choice_conceptual",
          misconception_code: "base_rate_neglect",
          misconception_tag: "基础率谬误 · 同源变式",
          question: "【同源变式】若罕见病发病率为 0.2%，检测灵敏度与特异度均为 98%，阳性者真实患病概率更接近？",
          options: { A: "约 9%", B: "约 50%", C: "约 98%" },
          hint: "用 10,000 人自然频率表列出真阳性与假阳性人数。",
        }),
      });
    });

    // Click 1 inside PDF reader: Step 3 (自测闭环) in SampleExperienceShowcase tablist
    const step3Btn = page
      .locator('[data-testid="sample-experience-showcase"] [role="tablist"] button')
      .nth(2);
    await expect(step3Btn).toBeVisible({ timeout: 15_000 });
    await step3Btn.click();
    // Click 2: Launch paired self-check drills from PDF reader
    const practiceFromPdfBtn = page.getByTestId("sample-showcase-practice-btn");
    await expect(practiceFromPdfBtn).toBeVisible({ timeout: 15_000 });
    await practiceFromPdfBtn.click();
    await page.waitForURL(/\/learning\/practice/, { timeout: 20_000 });

    // Click 3: Wait for auto-started question to mount and submit/check answer -> ReviewFeedback renders isomorphic variant surface
    const checkAnswerBtn = page.locator('[data-practice-enter-target="true"]').first();
    await expect(checkAnswerBtn).toBeVisible({ timeout: 20_000 });
    await checkAnswerBtn.click();

    // Privacy & noise redline: Web AI relay button must be hidden in ReviewFeedback
    const variantEntry = page
      .locator(
        '[data-testid="open-isomorphic-transfer-btn"], [data-testid="review-exam-variant-preview"], [data-testid="isomorphic-variant-trigger"]',
      )
      .first();
    await expect(variantEntry).toBeVisible({ timeout: 20_000 });
    await expect(page.getByTestId("review-open-web-ai-relay-btn")).toHaveCount(0);

    // Also open and generate the stubbed isomorphic variant to verify zero-error rendering
    const openTransferBtn = page.getByTestId("open-isomorphic-transfer-btn");
    if (await openTransferBtn.isVisible().catch(() => false)) {
      await openTransferBtn.click();
      const triggerVariantBtn = page.getByTestId("isomorphic-variant-trigger");
      await expect(triggerVariantBtn).toBeVisible({ timeout: 10_000 });
      await triggerVariantBtn.click();
      await expect(page.getByText(/【同源变式】若罕见病发病率为/)).toBeVisible({ timeout: 10_000 });
    }
    await saveShot(page, "01c-persona1-pdf-to-variant-1440x900.png");

    expect(pageErrors).toEqual([]);
    expect(badResponses).toEqual([]);
  });

  test("Persona 2 (Exam Crammer): TodayReviewTab <= 1 top banner, FIRe saved-reviews feedback on hero front, 0 duplicate overdue rescue card", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.addInitScript(() => {
      try {
        localStorage.setItem("deeptutor-language", "zh");
        localStorage.setItem("deeptutor-theme", "light");
      } catch {
        // Sandboxed iframes without allow-same-origin intentionally forbid localStorage
      }
    });

    // Augment both workbench-bootstrap and summary to exercise high-overdue + low-maintenance (DR<=0.78) + FIRe saved-reviews simultaneously
    const augmentedSummary = {
      total: 120,
      due: 45,
      overdue: 45,
      daily_budget: 20,
      completed_today: 6,
      reviewed_today: 6,
      new_available: 12,
      unseen_bank_total: 25,
      new_cards_per_day: 15,
      desired_retention: 0.75,
      vacation_active: false,
      fire_saved_reviews_7d: 9,
      avg_retrievability: 0.78,
      projected_retrievability: 0.91,
    };
    await page.route("**/workbench-bootstrap*", async (route) => {
      const upstream = await route.fetch();
      const body = await upstream.json();
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...body,
          practice_summary: {
            ...(body.practice_summary ?? {}),
            ...augmentedSummary,
          },
          today_queue: {
            ...(body.today_queue ?? {}),
            total_due: 45,
            new_available: 12,
            unseen_bank_total: 25,
          },
        }),
      });
    });
    await page.route("**/api/practice/summary*", async (route) => {
      const upstream = await route.fetch();
      const body = await upstream.json();
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...body,
          ...augmentedSummary,
        }),
      });
    });

    await page.goto("/learning/practice", { waitUntil: "domcontentloaded" });
    const firePill = page.getByTestId("review-fire-saved-pill");
    await expect(firePill).toBeVisible({ timeout: 20_000 });
    await expect(firePill).toHaveAttribute("data-fire-saved", "9");
    await expect(firePill).toContainText("9");

    // Top banner slot MUST contain <= 1 child banner (overdue wins over low-maintenance DR=0.75)
    const slot = page.getByTestId("today-top-banner-slot");
    await expect(slot).toBeVisible();
    const bannerCount = await slot.locator("> *").count();
    expect(bannerCount, "TodayReviewTab top banners").toBeLessThanOrEqual(1);
    await expect(page.getByTestId("today-overdue-rescue-card")).toBeVisible();
    await expect(page.getByTestId("low-maintenance-active-banner")).toHaveCount(0);

    await assertZeroHorizontalOverflow(page, "Persona 2 /learning/practice 1440x900");
    await saveShot(page, "02-persona2-review-today-1440x900.png");

    // Expand planning drawer & scroll it into view -> verify 0 duplicate second overdue rescue card (real testid: r79-backlog-rescue-card)
    const drawer = page.getByTestId("review-planning-health-drawer");
    await drawer.locator("summary").click();
    await expect(page.getByTestId("r79-retention-strip")).toBeVisible({ timeout: 15_000 });
    await drawer.scrollIntoViewIfNeeded();
    await page.waitForTimeout(400);
    await expect(page.getByTestId("r79-backlog-rescue-card")).toHaveCount(0);
    await saveShot(page, "02b-persona2-review-drawer-no-dup-1440x900.png");
  });

  test("Persona 3 (Unified Islands Learner): Notes 5->1, Library 4->1, Courses -> StudyWorkspace direct entry, all legacy redirects zero-404", async ({
    page,
    request,
  }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.addInitScript(() => {
      try {
        localStorage.setItem("deeptutor-language", "zh");
        localStorage.setItem("deeptutor-theme", "light");
      } catch {
        // Sandboxed iframes without allow-same-origin intentionally forbid localStorage
      }
    });

    const pageErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));

    // Seed one real active course via real backend API (unique name for idempotency) so Courses -> StudyWorkspace direct entry is live!
    const courseName = `Boost4B 线性代数研读 ${Date.now().toString().slice(-4)}`;
    const createRes = await request.post("/api/courses", {
      data: { name: courseName, description: "矩阵分解与特征值" },
    });
    expect(createRes.ok(), "POST /api/courses").toBe(true);
    const createdCourse = (await createRes.json()) as { id?: string; course?: { id?: string } };
    const courseId = createdCourse.id ?? createdCourse.course?.id ?? "";
    expect(courseId).toBeTruthy();

    // 1. Notes 5->1: legacy /space/journal smoothly redirects to /notebooks?tab=journal
    const journalResp = await page.goto("/space/journal", { waitUntil: "domcontentloaded" });
    expect(journalResp?.status()).toBeLessThan(400);
    await expect(page).toHaveURL(/\/notebooks\?tab=journal/);
    await expect(page.getByTestId("notebooks-tab-wiki")).toBeVisible({ timeout: 20_000 });
    await expect(page.getByTestId("notebooks-tab-highlights")).toBeVisible();
    await expect(page.getByTestId("notebooks-tab-mistakes")).toBeVisible();
    await expect(page.getByTestId("notebooks-tab-notebooks")).toBeVisible();
    await expect(page.getByTestId("notebooks-tab-journal")).toBeVisible();
    await expect(page.getByTestId("notebooks-tab-journal")).toHaveAttribute("aria-checked", "true");
    await expect(page.getByTestId("notebooks-journal-panel")).toBeVisible();
    await page.waitForTimeout(800);
    await assertZeroHorizontalOverflow(page, "Persona 3 /notebooks?tab=journal");
    await saveShot(page, "03a-persona3-notebooks-unified-1440x900.png");

    // Legacy /learning/outcomes redirects smoothly to /notebooks?tab=cheatsheets
    const outcomesResp = await page.goto("/learning/outcomes", { waitUntil: "domcontentloaded" });
    expect(outcomesResp?.status()).toBeLessThan(400);
    await expect(page).toHaveURL(/\/notebooks\?tab=cheatsheets/);

    // 2. Library 4->1: Materials view has all 4 category pills (All / Textbook / Exam / Video) + unified top tabs
    const libResp = await page.goto("/learning/reading/materials", { waitUntil: "domcontentloaded" });
    expect(libResp?.status()).toBeLessThan(400);
    await expect(page.getByTestId("material-category-all")).toBeVisible({ timeout: 20_000 });
    await expect(page.getByTestId("material-category-textbook")).toBeVisible();
    await expect(page.getByTestId("material-category-exam")).toBeVisible();
    await expect(page.getByTestId("material-category-video")).toBeVisible();
    await expect(page.getByTestId("unified-library-tabs")).toBeVisible();
    // Wait for materials data (either installed sample material row or empty-state cards) so screenshot isn't mid-skeleton
    await expect(
      page
        .locator('[data-testid="sample-pack-install-stem"], a[href*="/learning/reading/"], [data-testid^="material-row-"]')
        .first(),
    ).toBeVisible({ timeout: 15_000 });
    await page.waitForTimeout(400);
    await assertZeroHorizontalOverflow(page, "Persona 3 /learning/reading/materials");
    await saveShot(page, "03b-persona3-library-unified-1440x900.png");

    // Legacy Library islands all redirect cleanly with 0 404
    for (const [oldPath, expectedPattern] of [
      ["/learning/reading", /\/learning\/reading\/materials\?view=collections/],
      ["/learning/watching", /\/learning\/reading\/materials\?view=video/],
      ["/learning/video-browser", /\/learning\/reading\/materials\?.*view=video/],
      ["/knowledge-bases", /\/learning\/reading\/materials\?view=packs/],
    ] as const) {
      const r = await page.goto(oldPath, { waitUntil: "domcontentloaded" });
      expect(r?.status(), oldPath).toBeLessThan(400);
      await expect(page, oldPath).toHaveURL(expectedPattern);
    }

    // 3. Courses -> StudyWorkspace direct entry: /courses redirects to /learning/mastery?view=courses
    const coursesResp = await page.goto("/courses", { waitUntil: "domcontentloaded" });
    expect(coursesResp?.status()).toBeLessThan(400);
    await expect(page).toHaveURL(/\/learning\/mastery\?view=courses/);
    const courseLink = page.getByRole("link", { name: courseName, exact: true });
    await expect(courseLink).toBeVisible({ timeout: 20_000 });
    const href = await courseLink.getAttribute("href");
    expect(href).toContain(`/learning/study/${courseId}`);
    await saveShot(page, "03c-persona3-courses-unified-1440x900.png");

    // Clicking the course enters StudyWorkspace directly in 1 click, with "Courses" rail highlighted!
    await courseLink.click();
    await expect(page).toHaveURL(new RegExp(`/learning/study/${courseId}`));
    await expect(page.locator("[data-course-study]")).toBeVisible({ timeout: 20_000 });
    const coursesRail = page.locator('nav a[href^="/learning/mastery"]').first();
    await expect(coursesRail).toBeVisible();
    await expect(coursesRail).toHaveAttribute("aria-current", "page");
    await assertZeroHorizontalOverflow(page, "Persona 3 StudyWorkspace");
    await saveShot(page, "03d-persona3-study-workspace-1440x900.png");

    // Navigating back to /learning/mastery resets the courses filter cleanly instead of staying stuck on ?view=courses
    await page.goto("/learning/mastery?view=courses", { waitUntil: "domcontentloaded" });
    await expect(page.getByTestId("course-hub-filter-courses")).toHaveAttribute("aria-checked", "true", { timeout: 15_000 });
    await page.getByTestId("course-hub-filter-all").click();
    await expect(page.getByTestId("course-hub-filter-all")).toHaveAttribute("aria-checked", "true");
    await expect(page).not.toHaveURL(/view=courses/);

    // Query-param collision redirect preserves user filters while forcing canonical discriminator
    const collisionResp = await page.goto("/space/journal?tab=wrong&q=linear", { waitUntil: "domcontentloaded" });
    expect(collisionResp?.status()).toBeLessThan(400);
    await expect(page).toHaveURL(/\/notebooks\?.*tab=journal/);
    await expect(page).toHaveURL(/q=linear/);

    expect(pageErrors).toEqual([]);
  });

  test("Persona 4 (Power User): Settings <= 8 core groups, legacy /settings/<old> zero blank screen, InlineVisualCard clearance at 1440x900 & 1680x1050", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.addInitScript(() => {
      try {
        localStorage.setItem("deeptutor-language", "zh");
        localStorage.setItem("deeptutor-theme", "light");
      } catch {
        // Sandboxed iframes without allow-same-origin intentionally forbid localStorage
      }
    });

    const pageErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));

    await page.goto("/settings/general", { waitUntil: "domcontentloaded" });
    const coreNav = page.getByTestId("settings-core-nav");
    await expect(coreNav).toBeVisible({ timeout: 20_000 });

    const coreLinks = coreNav.locator("a");
    const coreCount = await coreLinks.count();
    expect(coreCount, "Settings core nav count").toBeLessThanOrEqual(8);
    expect(coreCount).toBeGreaterThanOrEqual(6);

    const coreHrefs = await coreLinks.evaluateAll((els) =>
      els.map((el) => el.getAttribute("href")),
    );
    expect(coreHrefs).not.toContain("/settings/knowledge");
    expect(coreHrefs).not.toContain("/settings/appearance");

    const advDrawer = page.getByTestId("settings-advanced-drawer");
    await expect(advDrawer).toBeVisible();
    expect(await advDrawer.getAttribute("open")).toBeNull();

    // Inline theme shelf inside General
    await expect(page.getByTestId("general-inline-theme-shelf")).toBeVisible();
    await assertZeroHorizontalOverflow(page, "Persona 4 /settings/general 1440x900");
    await saveShot(page, "04a-persona4-settings-core-1440x900.png");

    // Every legacy /settings/<old> route (all 19+ original leaves & aliases) redirects/renders cleanly with zero blank screen and zero 404
    for (const oldRoute of [
      "/settings/appearance",
      "/settings/theme",
      "/settings/progress",
      "/settings/learning-progress",
      "/settings/knowledge",
      "/settings/document-parsing",
      "/settings/parsing",
      "/settings/sync",
      "/settings/llm",
      "/settings/routing",
      "/settings/usage",
      "/settings/search",
      "/settings/voice",
      "/settings/multimodal",
      "/settings/starters",
      "/settings/learning",
      "/settings/workspace",
      "/settings/network",
      "/settings/data-migration",
      "/settings/memory",
      "/settings/archive",
      "/settings/labs",
      "/settings/tools",
      "/settings/capabilities",
      "/settings/about",
      "/settings/status",
    ]) {
      const resp = await page.goto(oldRoute, { waitUntil: "domcontentloaded" });
      expect(resp?.status(), oldRoute).toBeLessThan(400);
      const settingsRoot = page.locator("[data-settings-page]");
      await expect(settingsRoot, `${oldRoute} must render content`).toBeVisible({
        timeout: 20_000,
      });
      await expect
        .poll(
          async () =>
            settingsRoot.evaluate((el) => (el.textContent || "").trim().length).catch(() => 0),
          { timeout: 10_000, message: `${oldRoute} non-empty text` },
        )
        .toBeGreaterThan(20);
      if (oldRoute === "/settings/appearance") {
        await expect(page).toHaveURL(/\/settings\/general(?:\?[^#]*)?#appearance/);
        // Core alias must NOT erroneously open the Geek/Advanced drawer
        expect(await page.getByTestId("settings-advanced-drawer").getAttribute("open")).toBeNull();
      }
      if (oldRoute === "/settings/progress") {
        await saveShot(page, "04b-persona4-settings-progress-1440x900.png");
      }
      if (oldRoute === "/settings/knowledge") {
        await saveShot(page, "04c-persona4-settings-knowledge-geek-1440x900.png");
      }
    }

    // Browser Back after /settings/appearance redirect must NOT trap user in redirect loop
    await page.goto("/settings/network", { waitUntil: "domcontentloaded" });
    await expect(page.locator('[data-settings-page="network"]')).toBeVisible({ timeout: 15_000 });
    await page.goto("/settings/appearance", { waitUntil: "domcontentloaded" });
    await expect(page).toHaveURL(/\/settings\/general(?:\?[^#]*)?#appearance/);
    await page.goBack({ waitUntil: "domcontentloaded" });
    await expect(page).toHaveURL(/\/settings\/network/);

    // InlineVisualCard bottom perspective switcher clearance at 1440x900 and 1680x1050
    // Test REAL overflowing multi-turn thread + spatial3d lk:height/lucern-kit-height + multi-line expanded composer!
    const visualHtml = `<!doctype html><html><body style="margin:0;padding:12px;font-family:sans-serif;background:#faf8f4;color:#222;"><div class="kit-card" style="height:500px;display:flex;flex-direction:column;justify-content:space-between;border:1px solid #d9d0c3;border-radius:12px;padding:16px;background:#fff;box-sizing:border-box;"><div><strong style="font-size:15px;">三维空间几何交互图（Spatial3D 视角预设）</strong><p style="margin:6px 0 0;color:#666;font-size:13px;">验证长对话溢出 + 多行输入框展开时，底部视角切换条清晰可见且不被遮挡</p></div><svg viewBox="0 0 420 260" width="100%" height="260"><polygon points="90,210 210,160 330,210 210,250" fill="rgba(198,93,46,0.12)" stroke="#c65d2e" stroke-width="2"/><polygon points="90,210 210,40 330,210" fill="rgba(44,106,158,0.10)" stroke="#2c6a9e" stroke-width="2"/><line x1="210" y1="40" x2="210" y2="250" stroke="#c65d2e" stroke-dasharray="5 4" stroke-width="2"/></svg><div class="lk-seg" role="group" data-view-presets="1" id="perspective-bar" style="display:flex;flex-wrap:wrap;gap:8px;padding-top:10px;border-top:1px solid #e5dfd5;"><button data-view-preset="cavalier" aria-pressed="true" style="padding:6px 12px;border-radius:8px;border:1px solid #c65d2e;background:#c65d2e;color:#fff;font-size:12px;">斜二测</button><button data-view-preset="front" style="padding:6px 12px;border-radius:8px;border:1px solid #d9d0c3;background:#faf8f4;font-size:12px;">主视</button><button data-view-preset="top" style="padding:6px 12px;border-radius:8px;border:1px solid #d9d0c3;background:#faf8f4;font-size:12px;">俯视</button><button data-view-preset="left" style="padding:6px 12px;border-radius:8px;border:1px solid #d9d0c3;background:#faf8f4;font-size:12px;">左视</button><button data-view-preset="persp" style="padding:6px 12px;border-radius:8px;border:1px solid #d9d0c3;background:#faf8f4;font-size:12px;">透视/正交</button></div></div><script>setTimeout(function(){window.parent.postMessage({v:2,type:'lk:height',height:536},'*');},120);</script></body></html>`;

    const mockVisualSession = {
      session_id: "boost4b-visual-session",
      title: "Boost4B 3D 交互图底边距验收",
      created_at: 1700000000,
      updated_at: 1700000200,
      messages: [
        {
          id: 1,
          role: "user",
          content: "请先回顾三棱锥高线与斜二测画法的核心性质，再给我一个可切换视角的三维交互图。",
          created_at: 1700000001,
          events: [],
        },
        {
          id: 2,
          role: "assistant",
          content:
            "在立体几何中，斜二测画法（Cavalier Projection）保持横轴不变、纵轴减半且夹角为 45°，因此直观呈现空间层次的同时方便手绘还原。\n\n而在三视图（主视、俯视、左视）中，正交投影严格满足「长对正、高平齐、宽相等」，适合度量真实的线面夹角与截面形状。\n\n下面生成交互式三维几何体，你可以在卡片底部切换斜二测、主视、俯视、左视与透视/正交。",
          created_at: 1700000002,
          events: [],
        },
        {
          id: 3,
          role: "user",
          content: "画出正四棱锥三维交互图，并让我可以在底部切换不同视角观察。",
          created_at: 1700000003,
          events: [],
        },
        {
          id: 4,
          role: "assistant",
          content: "以下是三维交互图，请点击卡片底部的视角切换条观察不同投影视角。",
          created_at: 1700000004,
          events: [
            {
              type: "tool_result",
              content: "Visualization rendered",
              metadata: {
                tool_name: "visualize",
                tool_call_id: "vis-boost4b-1",
                tool_metadata: {
                  inline_visual: {
                    render_type: "html",
                    payload: { format: "html", data: visualHtml },
                    presentation: { title: "三维正四棱锥交互图", description: "底部视角切换条间距验收" },
                  },
                },
              },
            },
          ],
        },
      ],
    };

    await page.route("**/api/sessions/boost4b-visual-session*", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mockVisualSession),
      });
    });

    for (const vp of [
      { width: 1440, height: 900, tag: "1440x900" },
      { width: 1680, height: 1050, tag: "1680x1050" },
    ]) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await page.goto("/chat/boost4b-visual-session", { waitUntil: "domcontentloaded" });
      const iframeLoc = page.locator("iframe").first();
      await expect(iframeLoc, `InlineVisualCard iframe visible at ${vp.tag}`).toBeVisible({
        timeout: 20_000,
      });
      await page.waitForTimeout(800);

      // Expand composer to 4 lines to stress-test bottom clearance under realistic multi-line input!
      const composerTextarea = page.locator("textarea").first();
      if (await composerTextarea.isVisible().catch(() => false)) {
        await composerTextarea.fill("追问第一行：如果把顶点沿高线拉高 2 倍\n追问第二行：主视图中的腰长如何变化？\n追问第三行：俯视图投影面积会变化吗？\n追问第四行：请对照截面视角解释");
        await page.waitForTimeout(250);
      }

      // Scroll conversation to true bottom so the visual card sits directly above the expanded composer
      await page.evaluate(() => {
        const scrollRoot = document.querySelector("[data-chat-scroll-root]");
        if (scrollRoot) scrollRoot.scrollTop = scrollRoot.scrollHeight;
      });
      await page.waitForTimeout(400);

      const clearance = await page.evaluate(() => {
        const scrollRoot = document.querySelector("[data-chat-scroll-root]");
        const composerSurface = document.querySelector(".dt-composer-surface") || document.querySelector("textarea");
        const iframe = document.querySelector("iframe");
        if (!composerSurface || !iframe || !scrollRoot) return { hasIframe: false, gap: -999, iframeHeight: 0, overflowed: false };
        const iframeRect = iframe.getBoundingClientRect();
        const composerRect = composerSurface.getBoundingClientRect();
        const rootRect = scrollRoot.getBoundingClientRect();
        return {
          hasIframe: true,
          overflowed: scrollRoot.scrollHeight > scrollRoot.clientHeight + 20,
          iframeHeight: Math.round(iframeRect.height),
          iframeBottom: Math.round(iframeRect.bottom),
          scrollRootBottom: Math.round(rootRect.bottom),
          composerTop: Math.round(composerRect.top),
          gap: Math.round(composerRect.top - iframeRect.bottom),
        };
      });
      expect(clearance.hasIframe, `InlineVisualCard mounted at ${vp.tag}`).toBe(true);
      expect(clearance.overflowed, `Chat thread actually overflows & scrolls at ${vp.tag}`).toBe(true);
      expect(
        clearance.iframeHeight,
        `HtmlRenderer resized iframe via lk:height at ${vp.tag}`,
      ).toBeGreaterThanOrEqual(520);
      expect(
        clearance.gap,
        `InlineVisualCard bottom clearance above expanded multi-line composer at ${vp.tag} (iframeBottom=${clearance.iframeBottom}, composerTop=${clearance.composerTop})`,
      ).toBeGreaterThanOrEqual(24);
      await assertZeroHorizontalOverflow(page, `Persona 4 VisualCard ${vp.tag}`);
      await saveShot(page, `04d-persona4-visual-card-${vp.tag}.png`);
    }

    // Real dark-theme verification via the single authoritative Settings theme control
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/settings/general", { waitUntil: "domcontentloaded" });
    await expect(page.getByTestId("settings-core-nav")).toBeVisible({ timeout: 15_000 });
    const darkThemeBtn = page.getByRole("radio", { name: /^深色$|^Dark$/ }).first();
    await expect(darkThemeBtn).toBeVisible({ timeout: 15_000 });
    await darkThemeBtn.click();
    await expect
      .poll(async () => page.evaluate(() => document.documentElement.classList.contains("dark")), {
        timeout: 10_000,
      })
      .toBe(true);
    await page.waitForTimeout(300);
    await assertZeroHorizontalOverflow(page, "Persona 4 Dark Theme /settings/general");
    await saveShot(page, "04e-persona4-settings-dark-1440x900.png");

    expect(pageErrors).toEqual([]);
  });
});
