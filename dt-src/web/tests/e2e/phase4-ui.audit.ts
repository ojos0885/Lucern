import { mkdir } from "node:fs/promises";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

const SCREENSHOT_DIR =
  process.env.PHASE4_SCREENSHOT_DIR ||
  path.resolve(process.cwd(), ".playwright-phase4-shots");

const INTERNAL_TERM_RE =
  /\b(KST|BKT|FSRS|CBM|L0|L1|L2|M1|M2|M3|kaoyan_track|explanation_move|u_calc|u_linalg|u_prob|univ_stem|sub_kc_id|dedicated_verified|check_[a-z0-9_]+|m0_foundation_gaps|sync_class|remediate_gaps|step_scaffold_session_id)\b/;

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
    const nonCitationYellows: string[] = [];
    const nodes = document.querySelectorAll<HTMLElement>("body *");
    for (let i = 0; i < nodes.length; i += 1) {
      const el = nodes[i];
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
        st.backgroundColor.includes("255, 221, 0") ||
        st.color.includes("255, 221, 0") ||
        st.borderColor.includes("255, 221, 0")
      ) {
        nonCitationYellows.push(`${el.tagName}.${el.className}`);
        if (nonCitationYellows.length >= 5) break;
      }
    }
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
      nonCitationYellows,
    };
  });

  expect(metrics.docWidth, `${label}: no horizontal overflow`).toBeLessThanOrEqual(
    width + 1,
  );
  expect(metrics.katexErrors, `${label}: zero katex errors`).toBe(0);
  expect(metrics.fg, `${label}: fg !== bg`).not.toEqual(metrics.bg);
  expect(metrics.nonCitationYellows, `${label}: #FFDD00 exclusive`).toEqual([]);
  expect(metrics.visibleText, `${label}: zero internal terms`).not.toMatch(
    INTERNAL_TERM_RE,
  );
  expect(metrics.visibleText, `${label}: zero raw $ delimiters`).not.toMatch(
    RAW_MATH_DOLLAR_RE,
  );
}

async function installPhase4MockBackend(page: Page) {
  let activeTrack: "all" | "M1" | "M2" | "M3" = "all";
  let btwCallCount = 0;

  await page.routeWebSocket("**/ws/**", (ws) => {
    ws.onMessage(() => {});
  });

  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const pathname = url.pathname;
    const method = req.method().toUpperCase();

    if (pathname.endsWith("/auth/status") && method === "GET") {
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
    if (pathname.endsWith("/modules") && method === "GET") {
      return route.fulfill({ json: { modules: [] } });
    }
    if (pathname.endsWith("/settings/page-customization") && method === "GET") {
      return route.fulfill({
        json: {
          chat: {
            hidden_modes: [],
            controls: {
              skills: true,
              mcp: true,
              partners: true,
              preferences: true,
              voice: true,
            },
            starters: {},
          },
          learning: { hidden_features: [] },
        },
      });
    }
    if (pathname.endsWith("/settings") && method === "GET") {
      return route.fulfill({ json: { ui: {} } });
    }
    if (pathname.endsWith("/settings/llm-options") && method === "GET") {
      return route.fulfill({
        json: {
          active: { profile_id: "fixture", model_id: "local" },
          options: [
            {
              profile_id: "fixture",
              model_id: "local",
              profile_name: "Local Fixture",
              model_name: "Fixture Model",
              model: "local",
              provider: "local",
              is_active_default: true,
            },
          ],
        },
      });
    }
    if (pathname === "/api/settings/workspace/registrations" && method === "GET") {
      return route.fulfill({ json: { workspaces: [] } });
    }
    if (pathname === "/api/settings/workspace/resources" && method === "GET") {
      return route.fulfill({ json: { skills: [], mcp: [], knowledge_bases: [] } });
    }
    if (pathname.includes("/knowledge-bases") && method === "GET") {
      return route.fulfill({ json: [] });
    }
    if (pathname === "/api/dashboard/learning-index" && method === "GET") {
      return route.fulfill({
        json: {
          sources: {
            books: [],
            mastery: [],
            reading: [],
            watching: [],
            practice: [],
          },
          failed: [],
        },
      });
    }
    if (pathname === "/api/mastery-paths/topics" && method === "GET") {
      return route.fulfill({ json: { topics: [] } });
    }
    if (pathname === "/api/mastery-paths/topics/stem_u_prob_stage" && method === "GET") {
      return route.fulfill({
        json: {
          path_id: "stem_u_prob_stage",
          name: "概率论与数理统计",
          atlas_subject_id: "u_prob",
          grade_band: "university",
          placement_completed: true,
          session_count: 1,
          path_revision: 1,
          updated_at: 1700000000,
          metadata: {
            path_id: "stem_u_prob_stage",
            goal: "概率论与数理统计",
            description: "",
            emoji: "🎲",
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
            knowledge_point_id: "u_prob.u01.t01.s01",
            knowledge_point_name: "条件概率与全概率公式 $P(A\\mid B)$",
            knowledge_point_type: "concept",
            status: "learning",
            gate: "quantitative",
            mastery: 0.35,
            threshold: 0.85,
            reason: "",
            forgetting_risk: 0.1,
            pending_prompt: "",
            session_id: "sess_u_prob_1",
          },
          map: {
            name: "概率论与数理统计",
            counts: { mastered: 0, learning: 1, new: 1, total: 2 },
            due_reviews: 0,
            complete: false,
            modules: [
              {
                id: "u01",
                name: "第一单元 随机事件与概率",
                objective: "理解条件概率与贝叶斯公式",
                order: 1,
                mastered: 0,
                total: 2,
                knowledge_points: [
                  {
                    id: "u_prob.u01.t01.s01",
                    name: "条件概率与全概率公式 $P(A\\mid B)$",
                    type: "concept",
                    prerequisite_ids: [],
                    topic_source_ids: [],
                    status: "learning",
                    mastery: 0.35,
                    mastery_source: "",
                    override_note: "",
                  },
                  {
                    id: "u_prob.u01.t02.s01",
                    name: "随机过程平稳性 $\\mathbb{E}[X_t]$",
                    type: "concept",
                    prerequisite_ids: [],
                    topic_source_ids: [],
                    status: "new",
                    mastery: 0,
                    mastery_source: "",
                    override_note: "",
                  },
                ],
              },
            ],
          },
        },
      });
    }
    if (pathname.includes("/mastery-paths/") && pathname.endsWith("/sessions") && method === "GET") {
      return route.fulfill({
        json: {
          path_id: "stem_u_prob_stage",
          sessions: [
            {
              session_id: "sess_u_prob_1",
              title: "条件概率",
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
    if (pathname.endsWith("/weekly-plan") && method === "GET") {
      return route.fulfill({
        json: {
          path_id: "stem_u_prob_stage",
          subject_id: "u_prob",
          week_start: "2026-12-01",
          study_goal: "exam_sprint",
          weekly_minutes_budget: 180,
          study_days_per_week: 5,
          daily_budget_minutes: 36,
          target_exam_date: null,
          current_school_unit_id: "u01",
          active_unfolded_tiers: ["A", "B"],
          kaoyan_track: activeTrack,
          kaoyan_track_active_count: activeTrack === "M2" ? 0 : activeTrack === "M1" ? 313 : 375,
          kaoyan_track_pruned_count: activeTrack === "M2" ? 375 : activeTrack === "M1" ? 62 : 0,
          kaoyan_pruned_kc_ids: activeTrack === "all" ? [] : ["u_prob.u01.t02.s01"],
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
    if (pathname.endsWith("/pacing-preferences") && method === "PUT") {
      const body = req.postDataJSON() as { kaoyan_track?: "all" | "M1" | "M2" | "M3" };
      if (body.kaoyan_track) activeTrack = body.kaoyan_track;
      return route.fulfill({
        json: {
          path_id: "stem_u_prob_stage",
          subject_id: "u_prob",
          week_start: "2026-12-01",
          study_goal: "exam_sprint",
          weekly_minutes_budget: 180,
          study_days_per_week: 5,
          daily_budget_minutes: 36,
          target_exam_date: null,
          current_school_unit_id: "u01",
          active_unfolded_tiers: ["A", "B"],
          kaoyan_track: activeTrack,
          kaoyan_track_active_count: activeTrack === "M2" ? 0 : activeTrack === "M1" ? 313 : 375,
          kaoyan_track_pruned_count: activeTrack === "M2" ? 375 : activeTrack === "M1" ? 62 : 0,
          kaoyan_pruned_kc_ids: activeTrack === "all" ? [] : ["u_prob.u01.t02.s01"],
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
    if (pathname === "/api/sessions/sess_u_prob_1" && method === "GET") {
      return route.fulfill({
        json: { session_id: "sess_u_prob_1", id: "sess_u_prob_1", messages: [] },
      });
    }
    if (pathname === "/api/sessions/sess_chat_p4" && method === "GET") {
      return route.fulfill({
        json: {
          session_id: "sess_chat_p4",
          id: "sess_chat_p4",
          title: "高数极限讨论",
          messages: [
            {
              id: 101,
              session_id: "sess_chat_p4",
              role: "user",
              content: "为什么需要拉格朗日中值定理？",
              events: [],
              attachments: [],
              created_at: 1700000001,
            },
            {
              id: 102,
              session_id: "sess_chat_p4",
              role: "assistant",
              content:
                "拉格朗日中值定理把函数在区间整体上的平均变化率，与区间内部某一点处的瞬时变化率 $\\frac{f(b)-f(a)}{b-a} = f'(\\xi)$ 严格联系在一起。只要函数在闭区间连续且在开区间可导，就必然存在至少一个中间时刻，它的瞬时斜率正好等于整段路程的平均斜率。",
              events: [],
              attachments: [],
              metadata: {
                turn_pedagogy_meta: {
                  stage: "direct",
                  effective_band: "undergrad_exam",
                  pace_delta: 0,
                },
              },
              created_at: 1700000002,
            },
          ],
        },
      });
    }
    if (pathname === "/api/sessions" && method === "GET") {
      return route.fulfill({ json: { sessions: [] } });
    }
    if (pathname === "/api/chat/btw" && method === "POST") {
      btwCallCount += 1;
      if (btwCallCount === 1) {
        return route.fulfill({
          json: {
            answer: "条件概率满足 $P(A\\mid B)=\\frac{P(AB)}{P(B)}$，把样本空间缩小到事件发生的前提下重新归一化。",
            spoiler_guarded: true,
            spoiler_notice: "正在独立练习中，已保留关键一步，先试着用全概率拆分。",
            status: "ok",
            copyable_prompt: "",
            latency_ms: 35,
          },
        });
      }
      return route.fulfill({
        json: {
          answer: "",
          spoiler_guarded: false,
          spoiler_notice: "",
          status: "no_llm_configured",
          copyable_prompt: "请用通俗类比解释条件概率 $P(A|B)$，不要直接给出本题最终数值。",
          latency_ms: 8,
        },
      });
    }
    if (pathname.endsWith("/ask-hint") && method === "GET") {
      return route.fulfill({ json: { hint: "" } });
    }
    if (pathname.endsWith("/events") && method === "GET") {
      return route.fulfill({ json: { events: [] } });
    }
    return route.fulfill({ json: {} });
  });
}

test.describe("Phase 4 Track 4C 4-Combo Visual & Functional Audit", () => {
  for (const combo of [
    { theme: "light" as const, width: 1440, height: 900, tag: "1440-light" },
    { theme: "dark" as const, width: 1440, height: 900, tag: "1440-dark" },
    { theme: "light" as const, width: 390, height: 844, tag: "390-light" },
    { theme: "dark" as const, width: 390, height: 844, tag: "390-dark" },
  ]) {
    test(`phase4 surface matrix @ ${combo.tag}`, async ({ browser }) => {
      const context = await browser.newContext({
        viewport: { width: combo.width, height: combo.height },
      });
      await context.addInitScript((theme: string) => {
        localStorage.setItem("deeptutor-theme", theme);
        localStorage.setItem("deeptutor-language", "zh");
        localStorage.setItem("deeptutor-response-language", "zh");
      }, combo.theme);

      const page = await context.newPage();
      const guards = attachRuntimeGuards(page);
      await installPhase4MockBackend(page);

      // 1. University Mastery Catalog (10 subjects / 121 modules / 3,992 KCs on /learning)
      await page.goto("/learning", { waitUntil: "domcontentloaded" });
      await expect(page.getByTestId("stem-atlas-catalog-panel")).toBeVisible();
      await expect(
        page.getByRole("heading", { name: "十科 STEM 精通学习" }),
      ).toBeVisible();
      await expect(page.getByText(/3,992|3992/)).toBeVisible();
      await assertVisualCombo(page, combo.theme, combo.width, `${combo.tag}-catalog`);
      await saveShot(page, `phase4-catalog-${combo.tag}.png`);

      // 2. University Probability Stage + Symbol Bar + Kaoyan M2 warning + StudyOutline disclosure + /btw Alt+/
      await page.goto("/learning/mastery/stem_u_prob_stage/sessions/sess_u_prob_1", {
        waitUntil: "domcontentloaded",
      });
      await expect(page.getByTestId("subject-cockpit-bar")).toBeVisible();

      // Verify university symbol bar (collapsed by default) in expanded composer & clean plain-text placeholder
      await expect(page.getByTestId("stem-quick-symbol-bar-collapsed")).toBeVisible();
      const masteryPlaceholder = await page
        .locator("textarea")
        .first()
        .getAttribute("placeholder");
      expect(masteryPlaceholder ?? "").toContain("P(A | B)");
      expect(masteryPlaceholder ?? "").not.toContain("Amid");
      expect(masteryPlaceholder ?? "").not.toContain("$");

      // Open Pacing Drawer and switch to M1 then M2 on u_prob
      await page.getByTestId("cockpit-pacing-btn").click();
      await expect(page.getByTestId("curriculum-pacing-drawer")).toBeVisible();
      await page.getByTestId("pacing-kaoyan-track-M1").click();
      await expect(page.getByTestId("pacing-kaoyan-focus-summary")).toBeVisible();
      await page.getByTestId("pacing-kaoyan-track-M2").click();
      await expect(page.getByTestId("pacing-kaoyan-uprob-m2-warning")).toBeVisible();
      await assertVisualCombo(page, combo.theme, combo.width, `${combo.tag}-kaoyan`);
      await saveShot(page, `phase4-kaoyan-${combo.tag}.png`);

      // Close drawer (Escape) and verify StudyOutline folded disclosure on desktop
      await page.keyboard.press("Escape");
      if (combo.width >= 1280) {
        await expect(page.getByTestId("study-outline-pruned-toggle-u01")).toBeVisible();
      }

      // Open /btw via Alt+/ -> check KaTeX + spoiler guard -> follow-up -> no_llm_configured -> Esc close
      await page.keyboard.press("Alt+Slash");
      await expect(page.getByTestId("btw-overlay")).toBeVisible();
      await page.getByTestId("btw-followup-input").fill("条件概率怎么理解？");
      await page.getByTestId("btw-submit-btn").click();
      await expect(page.getByTestId("btw-spoiler-banner")).toBeVisible();
      await expect(page.getByTestId("btw-answer-text").locator(".katex")).toBeVisible();
      await assertVisualCombo(page, combo.theme, combo.width, `${combo.tag}-btw-spoiler`);
      await saveShot(page, `phase4-btw-${combo.tag}.png`);

      await page.getByTestId("btw-followup-input").fill("再举个例子");
      await page.getByTestId("btw-submit-btn").click();
      await expect(page.getByTestId("btw-no-llm-box")).toBeVisible();
      await expect(page.getByTestId("btw-copy-prompt-btn")).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(page.getByTestId("btw-overlay")).toHaveCount(0);

      // 3. Chat 4 Explanation Refinement Chips + /btw command intercept
      await page.goto("/chat/sess_chat_p4", { waitUntil: "domcontentloaded" });
      await expect(page.getByTestId("explanation-refinement-bar")).toBeVisible();
      await expect(page.getByTestId("explanation-chip-plain_analogy")).toBeVisible();
      await expect(page.getByTestId("explanation-chip-counterexample")).toBeVisible();
      await expect(page.getByTestId("explanation-chip-why_invent")).toBeVisible();
      await expect(page.getByTestId("explanation-chip-strict_textbook")).toBeVisible();
      await assertVisualCombo(page, combo.theme, combo.width, `${combo.tag}-chat-chips`);
      await saveShot(page, `phase4-chips-${combo.tag}.png`);

      const chatInput = page.locator("textarea").first();
      await chatInput.fill("/btw 为什么需要闭区间连续？");
      await chatInput.press("Enter");
      await expect(page.getByTestId("btw-overlay")).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(page.getByTestId("btw-overlay")).toHaveCount(0);

      guards.assertClean(combo.tag);
      await context.close();
    });
  }
});
