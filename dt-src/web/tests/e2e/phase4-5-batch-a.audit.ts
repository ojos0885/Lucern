import { mkdir } from "node:fs/promises";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

const SCREENSHOT_DIR =
  process.env.PHASE4_5_SCREENSHOT_DIR ||
  path.resolve(process.cwd(), ".playwright-phase4-5-shots");

const INTERNAL_TERM_RE =
  /\b(KST|BKT|FSRS|KCs|CBM|L0|L1|L2|h_math|j_math|u_prob|univ_stem|sub_kc_id|dedicated_verified)\b/;
const AMBIGUOUS_METRIC_RE = /\b\d+\s*·\s*\d+%?/;
const RAW_MATH_DOLLAR_RE = /\$\$[^$]+\$\$|\$[^$\n]{1,120}\$/;

async function saveShot(page: Page, filename: string) {
  await mkdir(SCREENSHOT_DIR, { recursive: true });
  await page.screenshot({
    path: path.join(SCREENSHOT_DIR, filename),
    animations: "disabled",
    caret: "hide",
  });
}

function attachRuntimeGuards(page: Page) {
  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];
  const badResponses: string[] = [];

  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });
  page.on("pageerror", (err) => {
    pageErrors.push(err.message);
  });
  page.on("response", (res) => {
    if (res.status() >= 400 && res.url().includes("/api/")) {
      badResponses.push(`${res.status()} ${res.request().method()} ${res.url()}`);
    }
  });

  return {
    assertClean(label: string) {
      expect(pageErrors, `${label}: pageerror`).toEqual([]);
      expect(consoleErrors, `${label}: console.error`).toEqual([]);
      expect(badResponses, `${label}: HTTP >= 400`).toEqual([]);
    },
  };
}

async function assertVisualCombo(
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
    const bodyStyle = getComputedStyle(document.body);
    const katexErrors = document.querySelectorAll(".katex-error").length;
    const clone = document.body.cloneNode(true) as HTMLElement;
    clone
      .querySelectorAll("script, style, .katex-mathml, input, textarea")
      .forEach((el) => el.remove());
    return {
      docWidth,
      katexErrors,
      fg: bodyStyle.color,
      bg: bodyStyle.backgroundColor,
      visibleText: clone.innerText || "",
    };
  });

  expect(metrics.docWidth, `${label}: no horizontal overflow`).toBeLessThanOrEqual(
    width + 1,
  );
  expect(metrics.katexErrors, `${label}: zero katex errors`).toBe(0);
  expect(metrics.fg, `${label}: fg !== bg`).not.toEqual(metrics.bg);
  expect(metrics.visibleText, `${label}: zero internal terms`).not.toMatch(
    INTERNAL_TERM_RE,
  );
  expect(metrics.visibleText, `${label}: zero ambiguous dot metrics`).not.toMatch(
    AMBIGUOUS_METRIC_RE,
  );
  expect(metrics.visibleText, `${label}: zero raw $ delimiters`).not.toMatch(
    RAW_MATH_DOLLAR_RE,
  );
}

async function installBatchAMockBackend(page: Page, withPrerequisites = false) {
  await page.routeWebSocket("**/ws/**", (ws) => {
    ws.onMessage(() => {});
  });

  const topicHmInWsB = {
    path_id: "stem_h_math_b",
    name: "高中数学",
    atlas_subject_id: "h_math",
    content_workspace_id: "ws_b",
    grade_band: "high_school",
    placement_completed: true,
    session_count: 1,
    path_revision: 1,
    updated_at: 1700000000,
    metadata: {
      path_id: "stem_h_math_b",
      goal: "高中数学",
      description: "",
      emoji: "📐",
      map_seed: 1,
      status: "active",
      created_at: 1700000000,
      updated_at: 1700000000,
    },
    sources: [],
    reviews: [],
    learner_profile: {
      prior_knowledge: "基础薄弱",
      target_level: "巩固核心",
      time_budget: "每天 30 分钟",
      teaching_strategy: "teach_first",
      preferences: "多举生活例子",
      notes: "注意条件边界",
    },
    next: {
      action: "study",
      knowledge_point_id: "h_math.u07.t02.s2",
      knowledge_point_name: "台体体积公式（$V = \\frac{1}{3}h(S_1+\\sqrt{S_1S_2}+S_2)$）",
      knowledge_point_type: "procedure",
      status: "learning",
      gate: "quantitative",
      mastery: 0.4,
      threshold: 0.85,
      reason: "",
      forgetting_risk: 0.1,
      pending_prompt: "",
      session_id: "sess_hm_1",
    },
    map: {
      name: "高中数学",
      counts: { mastered: 0, learning: 1, new: 1, total: 2 },
      due_reviews: 0,
      complete: false,
      modules: [
        {
          id: "u07",
          name: "第七单元 立体几何",
          objective: "掌握棱台体积与空间关系",
          order: 7,
          mastered: 0,
          total: 2,
          knowledge_points: [
            {
              id: "h_math.u07.t02.s2",
              name: "台体体积公式（$V = \\frac{1}{3}h(S_1+\\sqrt{S_1S_2}+S_2)$）",
              type: "procedure",
              prerequisite_ids: [],
              topic_source_ids: [],
              status: "learning",
              mastery: 0.4,
              mastery_source: "",
              override_note: "",
            },
          ],
        },
      ],
    },
  };

  if (withPrerequisites) {
    const unit = topicHmInWsB.map.modules[0];
    unit.id = "m0";
    unit.name = "先修知识补给";
    unit.total = 6;
    unit.knowledge_points = Array.from({ length: 6 }, (_, index) => ({
      ...unit.knowledge_points[0],
      id: "prereq-" + index,
      name: "先修知识点 " + (index + 1),
    }));
    topicHmInWsB.map.counts = { mastered: 0, learning: 6, new: 0, total: 6 };
  }

  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const pathname = url.pathname;
    const method = req.method().toUpperCase();
    const wsParam = url.searchParams.get("dt_workspace") ?? "";

    if (withPrerequisites && pathname.endsWith("/stem-atlas/subjects/h_math/outline")) {
      return route.fulfill({
        json: {
          editions: [{ edition_id: "pep_a_2019", edition_name_zh: "人教A版（2019）", is_default: true }],
          default_edition_id: "pep_a_2019",
          active_edition: null,
          modules: [],
        },
      });
    }

    if (pathname.endsWith("/auth/status")) {
      return route.fulfill({
        json: {
          enabled: false,
          authenticated: true,
          role: "learner",
          user_id: "local",
          learning_policy: null,
        },
      });
    }
    if (pathname.endsWith("/modules")) return route.fulfill({ json: { modules: [] } });
    if (pathname.endsWith("/settings/page-customization")) {
      return route.fulfill({
        json: {
          chat: { hidden_modes: [], controls: {}, starters: {} },
          learning: { hidden_features: [] },
        },
      });
    }
    if (pathname.endsWith("/settings")) return route.fulfill({ json: { ui: {} } });
    if (pathname.endsWith("/settings/llm-options")) {
      return route.fulfill({ json: { active: null, options: [] } });
    }
    if (pathname === "/api/settings/workspace/registrations") {
      return route.fulfill({
        json: {
          workspaces: [
            {
              workspace_id: "ws_a",
              kind: "workspace",
              follows_root: false,
              display_name: "Workspace A",
              path: "",
              archived: false,
              created_at: "2026-01-01T00:00:00Z",
              status: "ready",
              error: "",
            },
            {
              workspace_id: "ws_b",
              kind: "workspace",
              follows_root: false,
              display_name: "Workspace B",
              path: "",
              archived: false,
              created_at: "2026-01-01T00:00:00Z",
              status: "ready",
              error: "",
            },
          ],
        },
      });
    }
    if (pathname === "/api/settings/workspace/resources") {
      return route.fulfill({ json: { skills: [], mcp: [], knowledge_bases: [] } });
    }
    if (pathname.includes("/knowledge-bases")) return route.fulfill({ json: [] });
    if (pathname === "/api/dashboard/learning-index") {
      return route.fulfill({
        json: {
          sources: {
            books: [],
            mastery: [topicHmInWsB],
            reading: [],
            watching: [],
            practice: [],
          },
          failed: [],
        },
      });
    }
    if (pathname === "/api/mastery-paths/review-strategies") {
      return route.fulfill({ json: { strategies: [] } });
    }
    if (pathname.endsWith("/events") && pathname.includes("/mastery-paths/")) {
      return route.fulfill({ json: { events: [] } });
    }
    if (pathname.endsWith("/ask-hint") && pathname.includes("/mastery-paths/")) {
      return route.fulfill({ json: { hint: "" } });
    }
    if (pathname === "/api/sessions/capabilities") {
      return route.fulfill({ json: { submission_replacement: false } });
    }
    if (pathname === "/api/sessions" && method === "GET") {
      return route.fulfill({ json: { sessions: [] } });
    }
    if (pathname === "/api/mastery-paths/topics" && method === "GET") {
      return route.fulfill({ json: { topics: [topicHmInWsB] } });
    }
    if (pathname === "/api/mastery-paths/topics/stem_h_math_b" && method === "GET") {
      // Strictly enforce workspace isolation: 404 if requested from ws_a!
      if (wsParam && wsParam !== "ws_b") {
        return route.fulfill({ status: 404, json: { detail: "Topic not found in ws" } });
      }
      return route.fulfill({ json: topicHmInWsB });
    }
    if (pathname.endsWith("/sessions") && method === "GET") {
      return route.fulfill({
        json: {
          path_id: "stem_h_math_b",
          sessions: [
            {
              session_id: "sess_hm_1",
              title: "台体体积",
              created_at: 1700000000,
              updated_at: 1700000000,
              status: "active",
              active_turn_id: "",
              message_count: 0,
              last_message: "",
              pinned: false,
              archived: false,
              has_pending_question: false,
            },
          ],
        },
      });
    }
    if (pathname.endsWith("/step-scaffold/start") && method === "POST") {
      return route.fulfill({
        json: {
          session_id: "step_hm_1",
          path_id: "stem_h_math_b",
          problem_id: "prob_hm_1",
          atlas_kc_id: "h_math.u07.t02.s2",
          subject_id: "h_math",
          unit_id: "u07",
          kc_name_zh: "台体体积公式（$V = \\frac{1}{3}h(S_1+\\sqrt{S_1S_2}+S_2)$）",
          mode: "L1",
          phase: "p4_l1_scaffold",
          discipline_family: "math",
          mastery_tier: "practiced_assisted",
          stem_zh: "正四棱台上下底面积分别为 $4$ 与 $9$，高 $h=3$，求体积。",
          stem_en: "",
          angle: "standard",
          unseen: false,
          explicit_worked_example_mode: false,
          can_use_hints: true,
          cbm_required: false,
          current_step_index: 0,
          total_steps: 1,
          completed_step_ids: [],
          hint_levels_used: {},
          steps: [
            {
              step_id: "s1",
              step_index: 1,
              kc_id: "h_math.u07.t02.s2",
              prompt_zh: "代入计算台体体积",
              prompt_en: "",
              answer_type: "numeric",
              options: [],
              quantity_kind: "default",
              enforce_target_unit: false,
              unit_suffix: null,
              completed: false,
              hint_level_used: 0,
              max_hints: 2,
              action_zh: "",
              why_zh: "",
              worked_answer: null,
            },
          ],
          concept_rubric: [],
          completed: false,
          independent_pass: false,
          visualizer_engine: "html_kit_v2",
          visualizer_template_id: "math_geom_frustum",
          visualizer_html:
            "<!doctype html><html><body style='margin:0;padding:12px;font-family:sans-serif'><div>Kit v2 互动舞台</div></body></html>",
          diagram_svg:
            '<svg viewBox="0 0 360 220" role="img" aria-label="正四棱台示意"><polygon points="80,180 280,180 230,50 130,50" fill="none" stroke="currentColor" stroke-width="2" /></svg>',
        },
      });
    }
    if (pathname.endsWith("/chapter-checkpoint/start") && method === "POST") {
      return route.fulfill({
        json: {
          checkpoint_id: "chk_pre_e2e",
          path_id: "stem_h_math_b",
          module_id: "u07",
          module_name: "第七单元 立体几何",
          mode: "pretest",
          time_limit_sec: 180,
          hints_enabled: false,
          pass_threshold_pct: 80,
          verifiable: true,
          unverifiable_reason: "",
          unseen_transfer_count: 0,
          questions: [
            {
              item_id: "q1",
              kc_id: "h_math.u07.t01.s1",
              kc_name: "柱体与锥体",
              question: "第 1 题：已知半径 $r = 2$，求圆面积。",
              question_type: "choice",
              options: { A: "$4\\pi$", B: "$2\\pi$", C: "$8\\pi$", D: "$\\pi$" },
              is_unseen_transfer: false,
            },
            {
              item_id: "q2",
              kc_id: "h_math.u07.t02.s1",
              kc_name: "台体结构",
              question: "第 2 题：棱台上下底面的位置关系是？",
              question_type: "choice",
              options: { A: "平行", B: "垂直" },
              is_unseen_transfer: false,
            },
            {
              item_id: "q3",
              kc_id: "h_math.u07.t03.s1",
              kc_name: "空间距离",
              question: "第 3 题：点到平面距离定义为？",
              question_type: "choice",
              options: { A: "垂线段长度", B: "斜线段长度" },
              is_unseen_transfer: false,
            },
          ],
        },
      });
    }
    if (
      pathname === "/api/question-notebook/practice/summary" ||
      pathname === "/api/practice/summary"
    ) {
      return route.fulfill({
        json: {
          total: 15,
          mistakes: 1,
          due: 0,
          overdue: 0,
          reviewed_today: 2,
          next_due_at: null,
          day_end: 100,
          timezone: "UTC",
          daily_budget: 20,
        },
      });
    }
    if (
      pathname === "/api/question-notebook/practice/today-queue" ||
      pathname === "/api/practice/today-unified"
    ) {
      return route.fulfill({
        json: {
          total_due: 1,
          daily_budget: 20,
          estimated_minutes: 5,
          breakdown: { practice: 0, mastery: 1, sprint: 0 },
          items: [
            {
              id: "u1",
              kind: "mastery",
              title: "台体体积 $V = 19$",
              href: "/learning/mastery/stem_h_math_b",
              priority: 1,
            },
          ],
          kc_mastery_summary: [
            {
              kc_id: "j_math.u06.t04.s2",
              label: "角 $ \\alpha $ 与全等判定",
              p_mastery: 0.72,
              status: "in_progress",
            },
          ],
        },
      });
    }
    if (
      pathname === "/api/question-notebook/practice/subjects/overview" ||
      pathname === "/api/review/subjects-overview"
    ) {
      return route.fulfill({
        json: {
          timezone: "UTC",
          total_cards: 15,
          total_due: 0,
          total_overdue: 0,
          uncategorized_count: 0,
          backfill_pending: false,
          unavailable_workspaces: [],
          stem_groups: {
            junior_high: [],
            high_school: [
              {
                subject_id: "h_math",
                grade_band: "high_school",
                track: "stem",
                name: "高中数学",
                activated: true,
                linked_path_id: "stem_h_math_b",
                content_workspace_id: "ws_b",
                total_kcs: 10,
                covered_kcs: 3,
                total_cards: 15,
                due_count: 0,
                overdue_count: 0,
                unresolved_mistakes: 1,
                leech_count: 0,
                avg_mastery_pct: 91,
                avg_retrievability_pct: 84,
                modules: [],
              },
            ],
            university: [],
          },
          custom_subjects: [],
        },
      });
    }
    if (pathname === "/api/question-notebook/practice/staged-cards") {
      return route.fulfill({
        json: {
          items: [],
          auto_enqueued_items: [],
          pending_count: 0,
          auto_enqueued_count: 0,
        },
      });
    }
    if (pathname === "/api/question-notebook/practice/reminder-prefs") {
      return route.fulfill({
        json: {
          enabled: false,
          reminder_time: "20:00",
          asked_once: false,
          timezone: "UTC",
          calendar_event_id: "",
          updated_at: 0,
        },
      });
    }
    if (pathname === "/api/question-notebook/practice/study-target") {
      return route.fulfill({
        json: {
          exam_date: null,
          exam_source: "",
          days_to_exam: null,
          daily_budget: 20,
          new_cards_per_day: 5,
          extra_new_today: 0,
          desired_retention: 0.9,
          base_retention: 0.9,
        },
      });
    }
    if (pathname === "/api/question-notebook/practice/history") {
      return route.fulfill({
        json: {
          items: [],
          session_runs: [],
          next_cursor: null,
          has_more: false,
          unavailable_workspaces: [],
        },
      });
    }
    if (pathname.includes("/diagnosis")) {
      return route.fulfill({
        json: {
          subject_id: "h_math",
          subject_name: "",
          grade_band: "high_school",
          days: 30,
          kpis: {
            covered_kcs: 3,
            total_kcs: 10,
            avg_mastery_pct: 91,
            avg_r_pct: 84,
            independent_accuracy_pct: 85,
            independent_graded: 6,
            due_count: 0,
            unresolved_mistakes: 1,
            leech_count: 0,
          },
          modules: [
            {
              module_id: "h_math.u07",
              name: "立体几何",
              order: 7,
              total_kcs: 5,
              covered_kcs: 3,
              avg_mastery_pct: 91,
              due_count: 0,
              unresolved_mistakes: 1,
              evidence_counts: {
                independent: 3,
                pending: 0,
                hinted: 0,
                revealed: 0,
                unmastered: 0,
              },
              kcs: [],
            },
          ],
          top_misconceptions: [],
          prereq_root_causes: [],
        },
      });
    }
    if (pathname.startsWith("/api/mastery-paths/enrichment/unit/")) {
      return route.fulfill({
        json: {
          subject_id: "h_math",
          unit_id: "u07",
          boss_count: 0,
          unit_boss_problems: [],
          source_slice_refs: [],
        },
      });
    }
    if (pathname.startsWith("/api/sessions/sess_hm_1")) {
      return route.fulfill({
        json: {
          session_id: "sess_hm_1",
          id: "sess_hm_1",
          title: "台体体积",
          created_at: 1700000000,
          updated_at: 1700000000,
          status: "idle",
          active_turn_id: "",
          preferences: {
            workspace_mode: "mastery",
            mastery_path_id: "stem_h_math_b",
            mastery_session_mode: "study",
            workspace_id: "ws_b",
            knowledge_bases: [],
            skills: [],
            mcp: [],
          },
          messages: [],
          active_turns: [],
        },
      });
    }
    return route.fulfill({ json: {} });
  });
}

test("Desktop outline first screen fits the six prerequisites above review", async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem("deeptutor-language", "zh");
    localStorage.setItem("deeptutor-response-language", "zh");
  });
  await installBatchAMockBackend(page, true);
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto("/learning/mastery/stem_h_math_b?dt_workspace=ws_b", {
    waitUntil: "domcontentloaded",
  });
  await page.getByTestId("path-tab-outline").click();
  await expect(page.getByTestId("mastery-edition-switcher")).toBeVisible();
  await page.getByTestId("mastery-outline-mode-outline").click();

  const scroll = page.getByTestId("mastery-outline-scroll");
  const items = scroll.locator("#mastery-outline-start .dt-outline-module:first-child li button");
  await expect(items).toHaveCount(6);
  const review = page.getByTestId("review-plan-collapse-btn");
  await expect(review).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  for (const viewport of [
    { width: 1366, height: 768 },
    { width: 1280, height: 800 },
    { width: 1440, height: 900 },
  ]) {
    await page.setViewportSize(viewport);
    await scroll.evaluate((el) => { el.scrollTop = 0; });
    await expect.poll(async () => {
      const [container, last, footer] = await Promise.all([
        scroll.boundingBox(), items.last().boundingBox(), review.boundingBox(),
      ]);
      if (!container || !last || !footer) return -Infinity;
      const bottom = Math.min(container.y + container.height, footer.y, viewport.height);
      return bottom - (last.y + last.height);
    }, { message: "All six prerequisites visible at " + viewport.width }).toBeGreaterThanOrEqual(0);
  }
});

test.describe("Phase 4.5 Batch A 4-Combo Visual & Functional Audit", () => {
  for (const combo of [
    { theme: "light" as const, width: 1440, height: 900, tag: "1440-light" },
    { theme: "dark" as const, width: 1440, height: 900, tag: "1440-dark" },
    { theme: "light" as const, width: 390, height: 844, tag: "390-light" },
    { theme: "dark" as const, width: 390, height: 844, tag: "390-dark" },
  ]) {
    test(`batch-a matrix @ ${combo.tag}`, async ({ browser }) => {
      const context = await browser.newContext({
        viewport: { width: combo.width, height: combo.height },
      });
      await context.addInitScript((theme: string) => {
        if (window.top !== window.self) return;
        localStorage.setItem("deeptutor-theme", theme);
        localStorage.setItem("deeptutor-language", "zh");
        localStorage.setItem("deeptutor-response-language", "zh");
      }, combo.theme);

      const page = await context.newPage();
      const guards = attachRuntimeGuards(page);
      await installBatchAMockBackend(page);

      // 1. Twin cross-workspace switch from ws_a -> ws_b with zero 404
      await page.goto("/learning?dt_workspace=ws_a", { waitUntil: "domcontentloaded" });
      await expect(page.getByTestId("stem-subject-continue-h_math")).toBeVisible();
      await page.getByTestId("stem-subject-continue-h_math").click();
      await expect(page).toHaveURL(/\/learning\/mastery\/stem_h_math_b\?dt_workspace=ws_b/);

      // Verify LearnerProfileCard unclipped inside its profile modal
      await page.getByTestId("open-learner-profile-btn").click();
      const profileCard = page.getByTestId("learner-profile-card");
      await expect(profileCard).toBeVisible();
      const clipped = await profileCard.evaluate((el) => el.scrollHeight > el.clientHeight + 2);
      expect(clipped, `${combo.tag}: LearnerProfileCard unclipped`).toBe(false);
      await page.keyboard.press("Escape");
      await expect(profileCard).toHaveCount(0);

      // 2. Centered Portal Pretest Modal: 1 question per screen, no 4/5 gold badge copy
      await page.getByTestId("path-tab-outline").click();
      await page.getByTestId("chapter-pretest-trigger-btn").click();
      const dialog = page.getByRole("dialog");
      await expect(dialog).toBeVisible();
      await expect(page.getByTestId("boss-question-1")).toBeVisible();
      await expect(page.getByTestId("boss-question-2")).toHaveCount(0);
      await expect(dialog).not.toContainText("4/5");
      await expect(dialog).not.toContainText("金章");
      await assertVisualCombo(page, combo.theme, combo.width, `${combo.tag}-pretest-modal`);
      await saveShot(page, `batch-a-pretest-${combo.tag}.png`);
      await page.keyboard.press("Escape");
      await expect(dialog).toHaveCount(0);

      // 3. Kit v2 + diagram_svg stage in StepScaffoldCard & title formula hiding
      await page.goto("/learning/mastery/stem_h_math_b/sessions/sess_hm_1?dt_workspace=ws_b", {
        waitUntil: "domcontentloaded",
      });
      await page.getByTestId("launch-step-scaffold-btn").click();
      await expect(page.getByTestId("step-scaffold-card")).toBeVisible();
      await expect(page.getByTestId("step-scaffold-title")).not.toContainText("S_1");
      await expect(page.getByTestId("step-scaffold-diagram-svg")).toBeVisible();
      await expect(page.getByTestId("step-scaffold-diagram-stage")).toBeVisible();
      if (combo.width >= 1024) {
        await expect(page.getByTestId("step-scaffold-diagram-toggle")).toHaveAttribute(
          "aria-expanded",
          "true",
        );
      } else {
        await expect(page.getByTestId("step-scaffold-diagram-toggle")).toHaveAttribute(
          "aria-expanded",
          "false",
        );
        await page.getByTestId("step-scaffold-diagram-toggle").click();
      }
      await expect(page.getByTestId("step-scaffold-visualizer-iframe")).toHaveAttribute(
        "sandbox",
        "allow-scripts",
      );
      await assertVisualCombo(page, combo.theme, combo.width, `${combo.tag}-kit-stage`);
      await saveShot(page, `batch-a-kit-stage-${combo.tag}.png`);

      // 4. Review & Diagnosis workbench: zero raw $, zero h_math, zero 0 · 91%, zero KCs/FSRS
      await page.goto("/learning/practice?tab=diagnosis&subject=h_math", {
        waitUntil: "domcontentloaded",
      });
      await expect(page.getByTestId("review-scope-clear-btn").locator("..")).toContainText(
        "高中数学",
      );
      await expect(page.getByTestId("subject-diagnosis-panel")).toBeVisible();
      await expect(page.getByTestId("subject-diagnosis-panel")).toContainText("高中数学");
      await assertVisualCombo(page, combo.theme, combo.width, `${combo.tag}-diagnosis`);
      await saveShot(page, `batch-a-diagnosis-${combo.tag}.png`);

      guards.assertClean(combo.tag);
      await context.close();
    });
  }
});
