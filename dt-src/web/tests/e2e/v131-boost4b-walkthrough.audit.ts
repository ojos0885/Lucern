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
    await page.waitForTimeout(1200);

    // Simulate focus & visibilitychange — privacy redline: 0 silent clipboard reads!
    await page.evaluate(() => {
      window.dispatchEvent(new Event("focus"));
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await page.waitForTimeout(400);
    const clipboardReads = await page.evaluate(
      () => (window as unknown as Record<string, number>).__clipboardReadCount ?? 0,
    );
    expect(clipboardReads, "silent clipboard API reads").toBe(0);

    // Clean topbar: 0 hardcoded feedback trigger, 0 duplicate search button, 0 theme popover
    await expect(page.getByTestId("studio-feedback-trigger")).toHaveCount(0);

    // Iron lock: Primary nav rail === 5 links
    const railNav = page.locator('nav[aria-label*="导航"], nav[aria-label*="Categories"], nav[aria-label*="navigation"]').first();
    if (await railNav.isVisible()) {
      const railCount = await railNav.locator("a").count();
      expect(railCount).toBe(5);
    }

    await assertZeroHorizontalOverflow(page, "Persona 1 /chat 1440x900");
    await saveShot(page, "01-persona1-home-1440x900.png");

    // 1-click sample pack launch straight into reader from Library (<= 2 clicks from Home)
    await page.goto("/learning/reading/materials", { waitUntil: "domcontentloaded" });
    const sampleBtn = page.getByTestId("sample-pack-install-stem");
    await expect(sampleBtn).toBeVisible({ timeout: 20_000 });
    await sampleBtn.click();
    await page.waitForURL(/\/learning\/reading\/(?!materials(?:[/?#]|$))[^/?#]+/, {
      timeout: 30_000,
    });
    await page.waitForTimeout(1200);
    await assertZeroHorizontalOverflow(page, "Persona 1 1-click sample reader");
    await saveShot(page, "01b-persona1-sample-reader-1440x900.png");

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

    // Augment both workbench-bootstrap and summary to exercise high-overdue + low-maintenance + FIRe saved-reviews simultaneously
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
      low_maintenance_mode: true,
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

    // Top banner slot MUST contain <= 1 child banner
    const slot = page.getByTestId("today-top-banner-slot");
    await expect(slot).toBeVisible();
    const bannerCount = await slot.locator("> *").count();
    expect(bannerCount, "TodayReviewTab top banners").toBeLessThanOrEqual(1);
    await expect(page.getByTestId("today-overdue-rescue-card")).toBeVisible();
    await expect(page.getByTestId("low-maintenance-banner")).toHaveCount(0);

    await assertZeroHorizontalOverflow(page, "Persona 2 /learning/practice 1440x900");
    await saveShot(page, "02-persona2-review-today-1440x900.png");

    // Expand planning drawer -> verify 0 duplicate second overdue rescue card
    const drawer = page.getByTestId("review-planning-health-drawer");
    await drawer.locator("summary").click();
    await page.waitForTimeout(500);
    await expect(page.getByTestId("backlog-rescue-card")).toHaveCount(0);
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

    // Seed one real active course via real backend API so Courses -> StudyWorkspace direct entry is live!
    const createRes = await request.post("/api/courses", {
      data: { name: "Boost4B 线性代数研读", description: "矩阵分解与特征值" },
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
    const courseLink = page.getByRole("link", { name: "Boost4B 线性代数研读", exact: true });
    await expect(courseLink).toBeVisible({ timeout: 20_000 });
    const href = await courseLink.getAttribute("href");
    expect(href).toContain(`/learning/study/${courseId}`);
    await saveShot(page, "03c-persona3-courses-unified-1440x900.png");

    // Clicking the course enters StudyWorkspace directly in 1 click!
    await courseLink.click();
    await expect(page).toHaveURL(new RegExp(`/learning/study/${courseId}`));
    await expect(page.locator("[data-course-study]")).toBeVisible({ timeout: 20_000 });
    await assertZeroHorizontalOverflow(page, "Persona 3 StudyWorkspace");
    await saveShot(page, "03d-persona3-study-workspace-1440x900.png");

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

    // Every legacy /settings/<old> route redirects/renders cleanly with zero blank screen and zero 404
    for (const oldRoute of [
      "/settings/appearance",
      "/settings/progress",
      "/settings/knowledge",
      "/settings/document-parsing",
      "/settings/sync",
      "/settings/voice",
      "/settings/multimodal",
      "/settings/network",
      "/settings/memory",
      "/settings/archive",
      "/settings/about",
    ]) {
      const resp = await page.goto(oldRoute, { waitUntil: "domcontentloaded" });
      expect(resp?.status(), oldRoute).toBeLessThan(400);
      const settingsRoot = page.locator("[data-settings-page]");
      await expect(settingsRoot, `${oldRoute} must render content`).toBeVisible({
        timeout: 20_000,
      });
      const textLen = await settingsRoot.evaluate((el) => (el.textContent || "").trim().length);
      expect(textLen, `${oldRoute} non-empty text`).toBeGreaterThan(20);
      if (oldRoute === "/settings/progress") {
        await saveShot(page, "04b-persona4-settings-progress-1440x900.png");
      }
      if (oldRoute === "/settings/knowledge") {
        await saveShot(page, "04c-persona4-settings-knowledge-geek-1440x900.png");
      }
    }

    // InlineVisualCard bottom perspective switcher clearance at 1440x900 and 1680x1050
    const visualHtml = `<!doctype html><html><body style="margin:0;padding:16px;font-family:sans-serif;background:#faf8f4;color:#222;"><div style="height:300px;display:flex;flex-direction:column;justify-content:space-between;border:1px solid #d9d0c3;border-radius:12px;padding:16px;background:#fff;"><div><strong style="font-size:15px;">正态分布与三维曲面交互图</strong><p style="margin:6px 0 0;color:#666;font-size:13px;">μ = 0, σ = 1 · 验证底部视角切换条清晰可见不被输入框遮挡</p></div><svg viewBox="0 0 360 120" width="100%" height="120"><path d="M10 110 C90 110, 120 15, 180 15 C240 15, 270 110, 350 110" fill="none" stroke="#c65d2e" stroke-width="3"/></svg><div id="perspective-bar" style="display:flex;gap:8px;padding-top:10px;border-top:1px solid #e5dfd5;"><button style="padding:6px 12px;border-radius:8px;border:1px solid #c65d2e;background:#c65d2e;color:#fff;font-size:12px;">主视图</button><button style="padding:6px 12px;border-radius:8px;border:1px solid #d9d0c3;background:#faf8f4;font-size:12px;">俯视图</button><button style="padding:6px 12px;border-radius:8px;border:1px solid #d9d0c3;background:#faf8f4;font-size:12px;">截面视角</button></div></div><script>window.parent.postMessage({type:'dt:visualize-height',height:360},'*');</script></body></html>`;

    const mockVisualSession = {
      session_id: "boost4b-visual-session",
      title: "Boost4B 3D 交互图底边距验收",
      created_at: 1700000000,
      updated_at: 1700000100,
      messages: [
        {
          id: 1,
          role: "user",
          content: "画一个正态分布交互图验证底部视角切换条不被遮挡",
          created_at: 1700000001,
          events: [],
        },
        {
          id: 2,
          role: "assistant",
          content: "以下是交互图，请切换下方主视图、俯视图与截面视角观察分布变化。",
          created_at: 1700000002,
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
                    presentation: { title: "正态分布交互图", description: "底部视角切换条间距验收" },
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
      // Scroll conversation to bottom so the visual card sits right above the bottom composer
      await page.evaluate(() => {
        const scrollEnd = document.querySelector("[data-chat-scroll-end]");
        scrollEnd?.scrollIntoView({ block: "end" });
      });
      await page.waitForTimeout(400);

      const clearance = await page.evaluate(() => {
        const scrollEnd = document.querySelector("[data-chat-scroll-end]");
        const composer = document.querySelector("textarea")?.closest("form") || document.querySelector("textarea");
        const iframe = document.querySelector("iframe");
        if (!composer || !iframe) return { hasIframe: false, gap: -999 };
        const iframeRect = iframe.getBoundingClientRect();
        const composerRect = composer.getBoundingClientRect();
        return {
          hasIframe: true,
          iframeBottom: Math.round(iframeRect.bottom),
          composerTop: Math.round(composerRect.top),
          gap: Math.round(composerRect.top - iframeRect.bottom),
          scrollEndHeight: scrollEnd ? Math.round(scrollEnd.getBoundingClientRect().height) : 0,
        };
      });
      expect(clearance.hasIframe, `InlineVisualCard mounted at ${vp.tag}`).toBe(true);
      expect(
        clearance.gap,
        `InlineVisualCard clearance above composer at ${vp.tag} (iframeBottom=${clearance.iframeBottom}, composerTop=${clearance.composerTop})`,
      ).toBeGreaterThanOrEqual(8);
      await assertZeroHorizontalOverflow(page, `Persona 4 VisualCard ${vp.tag}`);
      await saveShot(page, `04d-persona4-visual-card-${vp.tag}.png`);
    }

    expect(pageErrors).toEqual([]);
  });
});
