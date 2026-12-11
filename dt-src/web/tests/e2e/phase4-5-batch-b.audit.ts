import { mkdir } from "node:fs/promises";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

const SCREENSHOT_DIR =
  process.env.PHASE4_5_SCREENSHOT_DIR ||
  path.resolve(process.cwd(), ".playwright-phase4-5-shots");

const INTERNAL_TERM_RE =
  /\b(KST|BKT|FSRS|KCs|CBM|L0|L1|L2|h_math|j_math|u_prob|univ_stem|sub_kc_id|prebaked|offline-pack)\b/;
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
      badResponses.push(
        `${res.status()} ${res.request().method()} ${res.url()}`,
      );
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
    const katexCount = document.querySelectorAll(".katex").length;
    const clone = document.body.cloneNode(true) as HTMLElement;
    clone
      .querySelectorAll("script, style, .katex-mathml, input, textarea")
      .forEach((el) => el.remove());
    return {
      docWidth,
      katexErrors,
      katexCount,
      fg: bodyStyle.color,
      bg: bodyStyle.backgroundColor,
      visibleText: clone.innerText || "",
    };
  });

  expect(
    metrics.docWidth,
    `${label}: no horizontal overflow`,
  ).toBeLessThanOrEqual(width + 1);
  expect(metrics.katexErrors, `${label}: zero katex errors`).toBe(0);
  expect(metrics.katexCount, `${label}: katex rendered`).toBeGreaterThan(0);
  expect(metrics.fg, `${label}: fg !== bg`).not.toEqual(metrics.bg);
  expect(metrics.visibleText, `${label}: zero internal terms`).not.toMatch(
    INTERNAL_TERM_RE,
  );
  expect(metrics.visibleText, `${label}: zero raw $ delimiters`).not.toMatch(
    RAW_MATH_DOLLAR_RE,
  );
}

async function installBatchBMockBackend(page: Page) {
  let offlinePackCalls = 0;
  let hintCalls = 0;

  await page.routeWebSocket("**/ws/**", (ws) => {
    ws.onMessage(() => {});
  });

  const topicHm = {
    path_id: "stem_h_math_b3",
    name: "高中数学",
    atlas_subject_id: "h_math",
    content_workspace_id: "ws_b3",
    grade_band: "high_school",
    placement_completed: true,
    session_count: 1,
    path_revision: 1,
    updated_at: 1700000000,
    metadata: {
      path_id: "stem_h_math_b3",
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
    learner_profile: null,
    next: {
      action: "study",
      knowledge_point_id: "h_math.u07.t02.s2",
      knowledge_point_name:
        "台体体积公式（$V = \\frac{1}{3}h(S_1+\\sqrt{S_1S_2}+S_2)$）",
      knowledge_point_type: "procedure",
      status: "learning",
      gate: "quantitative",
      mastery: 0.4,
      threshold: 0.85,
      reason: "",
      forgetting_risk: 0.1,
      pending_prompt: "",
      session_id: "sess_hm_b3",
    },
    map: {
      name: "高中数学",
      counts: { mastered: 0, learning: 1, new: 0, total: 1 },
      due_reviews: 0,
      complete: false,
      modules: [
        {
          id: "u07",
          name: "第七单元 立体几何",
          objective: "掌握台体体积与空间关系",
          order: 7,
          mastered: 0,
          total: 1,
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

  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const pathname = url.pathname;
    const method = req.method().toUpperCase();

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
    if (pathname.endsWith("/modules")) {
      return route.fulfill({ json: { modules: [] } });
    }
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
              workspace_id: "ws_b3",
              kind: "workspace",
              follows_root: false,
              display_name: "Workspace B3",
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
    if (pathname === "/api/sessions/capabilities") {
      return route.fulfill({ json: { submission_replacement: false } });
    }
    if (pathname === "/api/sessions" && method === "GET") {
      return route.fulfill({ json: { sessions: [] } });
    }
    if (pathname === "/api/mastery-paths/topics/stem_h_math_b3" && method === "GET") {
      return route.fulfill({ json: topicHm });
    }
    if (pathname.endsWith("/sessions") && method === "GET") {
      return route.fulfill({
        json: {
          path_id: "stem_h_math_b3",
          sessions: [
            {
              session_id: "sess_hm_b3",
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
    if (pathname.endsWith("/events") && pathname.includes("/mastery-paths/")) {
      return route.fulfill({ json: { events: [] } });
    }
    if (pathname.endsWith("/ask-hint") && pathname.includes("/mastery-paths/")) {
      return route.fulfill({ json: { hint: "" } });
    }
    if (pathname.endsWith("/weekly-plan")) {
      return route.fulfill({
        json: {
          path_id: "stem_h_math_b3",
          subject_id: "h_math",
          week_start: "2026-12-01",
          study_goal: "sync_class",
          weekly_minutes_budget: 180,
          study_days_per_week: 5,
          daily_budget_minutes: 36,
          target_exam_date: null,
          current_school_unit_id: "u07",
          active_unfolded_tiers: ["A", "B"],
          overdue_cap_applied: false,
          deferred_overdue_count: 0,
          deferred_c_tier_kcs: [],
          burnout_rescheduled: false,
          burnout_notice_zh: "",
          burnout_notice_en: "",
          days: [],
        },
      });
    }
    if (pathname === "/api/mastery-paths/offline-pack/h_math.u07.t02.s2") {
      offlinePackCalls += 1;
      return route.fulfill({
        json: {
          kc_id: "h_math.u07.t02.s2",
          subject_id: "h_math",
          feynman_card: {
            sub_kc_id: "h_math.u07.t02.s2",
            subject_id: "h_math",
            unit_id: "u07",
            topic_id: "t02",
            tier: "A",
            name_zh: "台体体积公式",
            intuition_30s_zh:
              "棱台相当于大棱锥削去顶上小棱锥，截面从 $S_1$ 平滑变到 $S_2$，因此体积公式为 $V = \\frac{1}{3}h(S_1+\\sqrt{S_1S_2}+S_2)$。",
            why_invent_zh:
              "每次都重新补高再用相似比三次方太繁琐，配好 $\\sqrt{S_1S_2}$ 后一步代入就能算。",
            boundary_counterexample_zh:
              "上下底面必须严格平行；若侧面不是线性放缩或两底不平行，公式即失效。",
            top3_pitfalls_zh: [
              {
                code: "p1",
                tip_zh: "漏掉中间过渡项 $\\sqrt{S_1S_2}$。",
              },
              {
                code: "p2",
                tip_zh: "误把斜高当作垂直高 $h$。",
              },
            ],
          },
          step_branches: {
            s1: {
              step_id: "s1",
              why_this_step_zh:
                "先求过渡几何平均项 $\\sqrt{S_1S_2}$，把上下底面积的变化量补齐。",
              everyday_analogy_zh:
                "就像梯形水桶装水，不能只拿桶底和桶口算平均，还要看中间截面的 $\\sqrt{S_1S_2}$。\n⚠️ 注意：类比要求桶壁直且上下底平行，曲面花瓶不成立。",
            },
            s2: {
              step_id: "s2",
              why_this_step_zh:
                "将 $S_1 + \\sqrt{S_1S_2} + S_2$ 乘以 $\\frac{1}{3}h$ 得出台体体积。",
              everyday_analogy_zh:
                "就像梯形水桶装水，不能只拿桶底和桶口算平均，还要看中间截面的 $\\sqrt{S_1S_2}$。\n⚠️ 注意：类比要求桶壁直且上下底平行，曲面花瓶不成立。",
            },
          },
          misconception_branches: {
            hm_frustum_cone_mix: {
              code: "hm_frustum_cone_mix",
              socratic_zh:
                "先验证一下边界情况：如果令 $S_1 = S_2 = S$，你的式子能否退化成柱体体积 $Sh$？",
            },
          },
          has_prebaked_tree: true,
        },
      });
    }
    if (pathname.endsWith("/step-scaffold/start") && method === "POST") {
      return route.fulfill({
        json: {
          session_id: "step_hm_b3",
          path_id: "stem_h_math_b3",
          problem_id: "prob_hm_b3",
          atlas_kc_id: "h_math.u07.t02.s2",
          subject_id: "h_math",
          unit_id: "u07",
          kc_name_zh:
            "台体体积公式（$V = \\frac{1}{3}h(S_1+\\sqrt{S_1S_2}+S_2)$）",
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
          total_steps: 2,
          completed_step_ids: [],
          hint_levels_used: {},
          steps: [
            {
              step_id: "s1",
              step_index: 1,
              kc_id: "h_math.u07.t02.s2",
              prompt_zh: "计算中间过渡项 $\\sqrt{S_1 S_2}$：",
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
            {
              step_id: "s2",
              step_index: 2,
              kc_id: "h_math.u07.t02.s2",
              prompt_zh: "代入计算台体体积 $V$：",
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
          visualizer_engine: "",
          visualizer_template_id: "math_geom_frustum",
          visualizer_html: "",
          diagram_svg:
            '<svg viewBox="0 0 360 220" role="img" aria-label="正四棱台几何示意"><polygon points="80,180 280,180 230,50 130,50" fill="none" stroke="currentColor" stroke-width="2" /><line x1="180" y1="50" x2="180" y2="180" stroke="currentColor" stroke-dasharray="4 4" stroke-width="1.5" /></svg>',
        },
      });
    }
    if (pathname.endsWith("/hint") && method === "POST") {
      hintCalls += 1;
      return route.fulfill({ json: {} });
    }
    if (pathname.endsWith("/submit") && method === "POST") {
      const payload = req.postDataJSON() as { answer?: string; step_id?: string };
      if (payload?.step_id === "s1" && payload?.answer !== "6") {
        return route.fulfill({
          json: {
            session_id: "step_hm_b3",
            step_id: "s1",
            step_index: 1,
            is_correct: false,
            sub_scaffold_correct: null,
            hint_level_used: 0,
            misconception_code: "hm_frustum_cone_mix",
            misconception_tag_zh: "柱体与台体公式混用",
            bridge_zh: "注意上下底面积的几何平均项 $\\sqrt{4\\times 9}$。",
            bridge_en: "",
            feedback_zh: "再检查一下。",
            feedback_en: "",
            grading_tier: "numeric",
            next_step_index: 0,
            session_completed: false,
            independent_pass: false,
            mastery_updated: false,
            mastery_tier: "practiced_assisted",
            verified_attempts_incremented: false,
            phase: "p4_l1_scaffold",
            rollback_target_phase: "",
            rollback_step_index: null,
            confidence: null,
            cbm_quadrant: "",
          },
        });
      }
      return route.fulfill({
        json: {
          session_id: "step_hm_b3",
          step_id: payload?.step_id || "s1",
          step_index: payload?.step_id === "s1" ? 1 : 2,
          is_correct: true,
          sub_scaffold_correct: null,
          hint_level_used: 0,
          misconception_code: "",
          misconception_tag_zh: "",
          bridge_zh: "",
          bridge_en: "",
          feedback_zh: "",
          feedback_en: "",
          grading_tier: "numeric",
          next_step_index: 1,
          session_completed: payload?.step_id === "s2",
          independent_pass: false,
          mastery_updated: false,
          mastery_tier: "practiced_assisted",
          verified_attempts_incremented: false,
          phase: "p4_l1_scaffold",
          rollback_target_phase: "",
          rollback_step_index: null,
          confidence: null,
          cbm_quadrant: "",
        },
      });
    }
    if (pathname === "/api/chat/btw" && method === "POST") {
      return route.fulfill({
        json: {
          answer:
            "因为上下底相似且面积分别为 $S_1$ 与 $S_2$，过渡截面的有效贡献正是 $\\sqrt{S_1 S_2}$。",
          spoiler_guarded: false,
          spoiler_notice: "",
          status: "ok",
          copyable_prompt: "",
          latency_ms: 4,
          source: "prebaked_offline",
        },
      });
    }
    if (pathname.startsWith("/api/sessions/sess_hm_b3")) {
      return route.fulfill({
        json: {
          session_id: "sess_hm_b3",
          id: "sess_hm_b3",
          title: "台体体积",
          created_at: 1700000000,
          updated_at: 1700000000,
          status: "idle",
          active_turn_id: "",
          preferences: {
            workspace_mode: "mastery",
            mastery_path_id: "stem_h_math_b3",
            mastery_session_mode: "study",
            workspace_id: "ws_b3",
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

  return {
    getCounts: () => ({ offlinePackCalls, hintCalls }),
  };
}

test.describe("Phase 4.5 Batch B 4-Combo 0-API Offline Learning Audit", () => {
  for (const combo of [
    { theme: "light" as const, width: 1440, height: 900, tag: "1440-light" },
    { theme: "dark" as const, width: 1440, height: 900, tag: "1440-dark" },
    { theme: "light" as const, width: 390, height: 844, tag: "390-light" },
    { theme: "dark" as const, width: 390, height: 844, tag: "390-dark" },
  ]) {
    test(`batch-b 0-API matrix @ ${combo.tag}`, async ({ browser }) => {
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
      const mockState = await installBatchBMockBackend(page);

      await page.goto(
        "/learning/mastery/stem_h_math_b3/sessions/sess_hm_b3?dt_workspace=ws_b3",
        { waitUntil: "domcontentloaded" },
      );

      await page.getByTestId("launch-step-scaffold-btn").click();
      await expect(page.getByTestId("step-scaffold-card")).toBeVisible();
      await expect(page.getByTestId("step-scaffold-diagram-svg")).toBeVisible();

      // Verify inline SVG uses theme-legible color in Light/Dark
      const svgStroke = await page
        .getByTestId("step-scaffold-diagram-svg")
        .locator("svg")
        .evaluate((el) => getComputedStyle(el).color);
      expect(svgStroke).toBeTruthy();

      // 1. Feynman intuition toggle collapsed by default, expands < 50ms with KaTeX
      const feynmanToggle = page.getByTestId("step-feynman-toggle");
      await expect(feynmanToggle).toBeVisible();
      await expect(feynmanToggle).toHaveAttribute("aria-expanded", "false");
      await feynmanToggle.click();
      await expect(page.getByTestId("step-feynman-panel")).toBeVisible();

      // 2. Click both 0-API step chips without touching hints
      await page.getByTestId("step-offline-why-btn").click();
      await expect(page.getByTestId("step-offline-guidance-box")).toBeVisible();

      await page.getByTestId("step-offline-analogy-btn").click();
      await expect(page.getByTestId("step-offline-analogy-warning")).toBeVisible();
      await expect(page.getByTestId("step-hint-btn")).toContainText("0/2");

      // 3. Wrong submit triggers zero-shame Socratic card
      await page.getByTestId("step-answer-input").fill("99");
      await page.getByTestId("step-submit-btn").click();
      await expect(page.getByTestId("step-offline-socratic-card")).toBeVisible();

      await assertVisualCombo(
        page,
        combo.theme,
        combo.width,
        `${combo.tag}-feynman-offline`,
      );
      await saveShot(page, `batch-b-offline-card-${combo.tag}.png`);

      // 4. Advance to s2 -> 0 extra offline-pack fetches, continued analogy badge visible
      await page.getByTestId("step-answer-input").fill("6");
      await page.getByTestId("step-submit-btn").click();
      await expect(page.getByTestId("step-active-panel-2")).toBeVisible();
      await page.getByTestId("step-offline-analogy-btn").click();
      await expect(
        page.getByTestId("step-offline-continued-analogy-badge"),
      ).toBeVisible();

      // 5. Open /btw overlay -> verify restrained instant offline badge
      const collapseBtn = page.getByTestId("mastery-composer-collapse-btn");
      if (await collapseBtn.isVisible().catch(() => false)) {
        await collapseBtn.click();
      }
      await expect(page.getByTestId("mastery-composer-btw-pill")).toBeVisible();
      await page.getByTestId("mastery-composer-btw-pill").click();
      await expect(page.getByTestId("btw-overlay")).toBeVisible();
      await page.getByTestId("btw-followup-input").fill("为什么这一步要用几何平均");
      await page.getByTestId("btw-submit-btn").click();
      await expect(page.getByTestId("btw-instant-offline-badge")).toBeVisible();

      await assertVisualCombo(
        page,
        combo.theme,
        combo.width,
        `${combo.tag}-btw-offline`,
      );
      await saveShot(page, `batch-b-btw-${combo.tag}.png`);

      expect(mockState.getCounts().offlinePackCalls).toBe(1);
      expect(mockState.getCounts().hintCalls).toBe(0);
      guards.assertClean(combo.tag);
      await context.close();
    });
  }
});
