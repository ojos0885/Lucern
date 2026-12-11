import { mkdir } from "node:fs/promises";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

const SCREENSHOT_DIR =
  process.env.PHASE3_SCREENSHOT_DIR ||
  path.resolve(process.cwd(), ".playwright-phase3-shots");

const INTERNAL_TERM_RE =
  /\b(KST|BKT|FSRS|CBM|L0|L1|L2|univ_stem|sub_kc_id|dedicated_verified|check_[a-z0-9_]+|m0_foundation_gaps|sync_class|remediate_gaps)\b/;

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
    return {
      docWidth,
      katexErrors,
      fg: bodyStyle.color,
      bg: bodyStyle.backgroundColor,
      text: document.body.innerText || "",
      nonCitationYellows,
    };
  });

  expect(metrics.docWidth, `${label}: no horizontal overflow`).toBeLessThanOrEqual(
    width + 1,
  );
  expect(metrics.katexErrors, `${label}: zero katex errors`).toBe(0);
  expect(metrics.fg, `${label}: fg !== bg`).not.toEqual(metrics.bg);
  expect(metrics.nonCitationYellows, `${label}: #FFDD00 exclusive`).toEqual([]);
  expect(metrics.text, `${label}: zero internal terms`).not.toMatch(
    INTERNAL_TERM_RE,
  );
}

async function installMockBackend(page: Page) {
  let currentKc = "h_chem.u01.t01.s01";
  let studyGoal: "sync_class" | "self_study" | "remediate_gaps" | "exam_sprint" =
    "sync_class";
  let currentSchoolUnitId: string | null = "u01";
  let targetExamDate: string | null = null;
  let activeTiers: Array<"A" | "B" | "C"> = ["A", "B"];
  const capturedPacingUpdates: Array<Record<string, unknown>> = [];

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
    if (pathname.includes("/mastery-paths/") && pathname.endsWith("/sessions") && method === "GET") {
      return route.fulfill({
        json: {
          path_id: "stem_h_chem_stage",
          sessions: [
            {
              session_id: "sess_stage_1",
              title: "物质的量浓度",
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
    if (pathname === "/api/mastery-paths/topics/stem_h_chem_stage" && method === "GET") {
      return route.fulfill({
        json: {
          path_id: "stem_h_chem_stage",
          name: "高中化学",
          atlas_subject_id: "h_chem",
          grade_band: "high_school",
          placement_completed: true,
          session_count: 1,
          path_revision: 1,
          updated_at: 1700000000,
          metadata: {
            path_id: "stem_h_chem_stage",
            goal: "高中化学",
            description: "",
            emoji: "🧪",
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
            knowledge_point_id: currentKc,
            knowledge_point_name: "沉淀溶解平衡 $K_{\\mathrm{sp}}$",
            knowledge_point_type: "procedure",
            status: "learning",
            gate: "quantitative",
            mastery: 0.4,
            threshold: 0.85,
            reason: "",
            forgetting_risk: 0.1,
            pending_prompt: "",
            session_id: "sess_stage_1",
          },
          map: {
            name: "高中化学",
            counts: { mastered: 0, learning: 1, new: 2, total: 3 },
            due_reviews: 0,
            complete: false,
            modules: [
              {
                id: "u01",
                name: "第一单元 物质转化与能量变化",
                objective: "掌握物质的量与热化学",
                order: 1,
                mastered: 0,
                total: 2,
                knowledge_points: [
                  {
                    id: "h_chem.u01.t01.s01",
                    name: "物质的量浓度 $c = \\frac{n}{V}$",
                    type: "procedure",
                    prerequisite_ids: [],
                    topic_source_ids: [],
                    status: "learning",
                    mastery: 0.4,
                    mastery_source: "",
                    override_note: "",
                  },
                  {
                    id: "h_chem.u01.t02.s01",
                    name: "沉淀溶解平衡 $K_{\\mathrm{sp}}$",
                    type: "procedure",
                    prerequisite_ids: ["h_chem.u01.t01.s01"],
                    topic_source_ids: [],
                    status: "new",
                    mastery: 0,
                    mastery_source: "",
                    override_note: "",
                  },
                ],
              },
              {
                id: "u02",
                name: "第二单元 化学反应速率与平衡",
                objective: "掌握速率与平衡常数",
                order: 2,
                mastered: 0,
                total: 1,
                knowledge_points: [
                  {
                    id: "h_chem.u02.t01.s01",
                    name: "电化学反应 $\\mathrm{e}^{-}$ 转移",
                    type: "procedure",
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

    if (pathname.endsWith("/step-scaffold/start") && method === "POST") {
      const body = req.postDataJSON() as {
        atlas_kc_id?: string;
        mode?: "L0" | "L1" | "L2";
      };
      currentKc = body.atlas_kc_id || currentKc;
      const mode = body.mode || "L1";
      const isL2 = mode === "L2";
      return route.fulfill({
        json: {
          session_id: `step_sess_${mode}_${currentKc}`,
          path_id: "stem_h_chem_stage",
          problem_id: "prob_hc_1",
          atlas_kc_id: currentKc,
          subject_id: "h_chem",
          unit_id: currentKc.includes(".u02.") ? "u02" : "u01",
          kc_name_zh:
            currentKc === "h_chem.u01.t02.s01"
              ? "沉淀溶解平衡 $K_{\\mathrm{sp}}$"
              : "物质的量浓度 $c = \\frac{n}{V}$",
          mode,
          phase: isL2 ? "p5_l2_transfer" : "p4_l1_scaffold",
          discipline_family: "chemistry",
          mastery_tier: "unseen",
          stem_zh: "物体下降 $ 4\\,\\text{m}$ 并配制 $0.5\\,\\text{mol/L}$ 溶液，求所需时间与溶质物质的量。",
          stem_en: "Drop $ 4\\,\\text{m}$ and prepare $0.5\\,\\text{mol/L}$ solution.",
          angle: "standard",
          unseen: isL2,
          explicit_worked_example_mode: false,
          can_use_hints: !isL2,
          cbm_required: isL2,
          current_step_index: 0,
          total_steps: 2,
          completed_step_ids: [],
          hint_levels_used: {},
          steps: [
            {
              step_id: "s1",
              step_index: 1,
              kc_id: currentKc,
              prompt_zh: "下降 $ 4\\,\\text{m}$ 对应位移数值是多少？",
              prompt_en: "Drop distance $ 4\\,\\text{m}$:",
              answer_type: "numeric",
              options: [],
              quantity_kind: "default",
              enforce_target_unit: false,
              unit_suffix: "$\\text{m}$",
              completed: false,
              hint_level_used: 0,
              max_hints: 3,
              action_zh: "",
              why_zh: "",
              worked_answer: null,
            },
            {
              step_id: "s2",
              step_index: 2,
              kc_id: currentKc,
              prompt_zh: "计算最终溶质物质的量：",
              prompt_en: "Final amount in moles:",
              answer_type: "numeric",
              options: [],
              quantity_kind: "default",
              enforce_target_unit: false,
              unit_suffix: "$\\text{mol}$",
              completed: false,
              hint_level_used: 0,
              max_hints: 3,
              action_zh: "",
              why_zh: "",
              worked_answer: null,
            },
          ],
          concept_rubric: [],
          completed: false,
          independent_pass: false,
          visualizer_engine: "",
          visualizer_template_id: "",
        },
      });
    }

    if (pathname.includes("/step-scaffold/") && pathname.endsWith("/submit") && method === "POST") {
      const body = req.postDataJSON() as { step_id?: string };
      const isStep1 = body.step_id === "s1";
      const isL2 = pathname.includes("_L2_");
      return route.fulfill({
        json: {
          session_id: "step_sess",
          step_id: body.step_id || "s1",
          step_index: isStep1 ? 1 : 2,
          is_correct: true,
          sub_scaffold_correct: null,
          hint_level_used: 0,
          misconception_code: "",
          misconception_tag_zh: "",
          bridge_zh: "",
          bridge_en: "",
          feedback_zh: "",
          feedback_en: "",
          grading_tier: "symbolic",
          next_step_index: isStep1 ? 1 : 2,
          session_completed: !isStep1,
          independent_pass: !isStep1 && isL2,
          mastery_updated: !isStep1 && isL2,
          mastery_tier: !isStep1 && isL2 ? "provisional_mastered" : "practiced_assisted",
          verified_attempts_incremented: !isStep1 && isL2,
          phase: isL2 ? "p5_l2_transfer" : "p4_l1_scaffold",
          rollback_target_phase: "",
          rollback_step_index: null,
        },
      });
    }

    if (pathname.endsWith("/weekly-plan") && method === "GET") {
      return route.fulfill({
        json: {
          path_id: "stem_h_chem_stage",
          subject_id: "h_chem",
          week_start: "2026-12-01",
          study_goal: studyGoal,
          weekly_minutes_budget: 180,
          study_days_per_week: 5,
          daily_budget_minutes: 36,
          target_exam_date: targetExamDate,
          current_school_unit_id: currentSchoolUnitId,
          active_unfolded_tiers: activeTiers,
          overdue_cap_applied: false,
          deferred_overdue_count: 0,
          deferred_c_tier_kcs: [],
          burnout_rescheduled: false,
          burnout_notice_zh: "",
          burnout_notice_en: "",
          days: [
            {
              day_index: 1,
              budget_minutes: 36,
              buckets: { new_min: 18, interleave_min: 10, delayed_min: 8 },
              m0_patch_kcs: [],
              new_lesson_kcs: ["h_chem.u01.t02.s01"],
              interleave_review_kcs: [],
              delayed_recall_kcs: [],
              unit_checkpoint_id: null,
            },
          ],
        },
      });
    }

    if (pathname.endsWith("/pacing-preferences") && method === "PUT") {
      const body = req.postDataJSON() as Record<string, unknown>;
      capturedPacingUpdates.push(body);
      if (typeof body.study_goal === "string") {
        studyGoal = body.study_goal as typeof studyGoal;
      }
      if ("current_school_unit_id" in body) {
        currentSchoolUnitId = (body.current_school_unit_id as string | null) ?? null;
      }
      if ("target_exam_date" in body) {
        targetExamDate = (body.target_exam_date as string | null) ?? null;
      }
      if (Array.isArray(body.active_unfolded_tiers)) {
        activeTiers = body.active_unfolded_tiers as typeof activeTiers;
      }
      return route.fulfill({
        json: {
          path_id: "stem_h_chem_stage",
          subject_id: "h_chem",
          week_start: "2026-12-01",
          study_goal: studyGoal,
          weekly_minutes_budget: 180,
          study_days_per_week: 5,
          daily_budget_minutes: 36,
          target_exam_date: targetExamDate,
          current_school_unit_id: currentSchoolUnitId,
          active_unfolded_tiers: activeTiers,
          overdue_cap_applied: false,
          deferred_overdue_count: 0,
          deferred_c_tier_kcs: [],
          burnout_rescheduled: false,
          burnout_notice_zh: "",
          burnout_notice_en: "",
          days: [
            {
              day_index: 1,
              budget_minutes: 36,
              buckets: { new_min: 18, interleave_min: 10, delayed_min: 8 },
              m0_patch_kcs: [],
              new_lesson_kcs: ["h_chem.u01.t02.s01"],
              interleave_review_kcs: [],
              delayed_recall_kcs: [],
              unit_checkpoint_id: null,
            },
          ],
        },
      });
    }

    if (pathname.endsWith("/ask-hint") && method === "GET") {
      return route.fulfill({ json: { hint: "" } });
    }
    if (pathname.endsWith("/events") && method === "GET") {
      return route.fulfill({ json: { events: [] } });
    }
    if (pathname === "/api/settings/workspace/registrations" && method === "GET") {
      return route.fulfill({ json: { workspaces: [] } });
    }
    if (pathname === "/api/sessions/sess_stage_1" && method === "GET") {
      return route.fulfill({
        json: { session_id: "sess_stage_1", id: "sess_stage_1", messages: [] },
      });
    }
    if (pathname.includes("/knowledge-bases") && method === "GET") {
      return route.fulfill({ json: [] });
    }
    return route.fulfill({ json: {} });
  });

  return { capturedPacingUpdates };
}

test.describe("Phase 3 Track 3B Learning Stage 4-Combo Visual & Functional Audit", () => {
  for (const combo of [
    { theme: "light" as const, width: 1440, height: 900, tag: "1440-light" },
    { theme: "dark" as const, width: 1440, height: 900, tag: "1440-dark" },
    { theme: "light" as const, width: 390, height: 844, tag: "390-light" },
    { theme: "dark" as const, width: 390, height: 844, tag: "390-dark" },
  ]) {
    test(`focused classroom stage @ ${combo.tag}`, async ({ browser }) => {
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
      const { capturedPacingUpdates } = await installMockBackend(page);

      await page.goto("/learning/mastery/stem_h_chem_stage/sessions/sess_stage_1", {
        waitUntil: "domcontentloaded",
      });
      await expect(page.getByTestId("subject-cockpit-bar")).toBeVisible();
      await expect(page.getByText("下一个")).toHaveCount(0);

      // 1. Default folded composer after launching StepScaffoldCard
      await page.getByTestId("launch-step-scaffold-btn").click();
      await expect(page.getByTestId("step-scaffold-card")).toBeVisible();
      await expect(page.getByTestId("mastery-composer-capsule")).toBeVisible();
      await assertVisualCombo(page, combo.theme, combo.width, `${combo.tag}-folded`);
      await saveShot(page, `stage-folded-${combo.tag}.png`);

      // 2. Expand composer via "/" shortcut & verify symbol bar folded, then collapse
      await page.keyboard.press("/");
      await expect(page.getByTestId("mastery-composer-collapse-btn")).toBeVisible();
      await expect(
        page
          .getByTestId("mastery-composer-panel")
          .getByTestId("stem-quick-symbol-bar-collapsed"),
      ).toBeVisible();
      await saveShot(page, `stage-expanded-${combo.tag}.png`);
      await page.getByTestId("mastery-composer-collapse-btn").click();
      await expect(page.getByTestId("mastery-composer-capsule")).toBeVisible();

      // Desktop outline click + non-blocking prereq callout
      if (combo.width >= 1280) {
        await page.getByTestId("study-outline-point-h_chem.u01.t02.s01").click();
        await expect(page.getByTestId("stem-prereq-callout")).toBeVisible();
        await expect(page.getByTestId("step-scaffold-card")).toBeVisible();
      }

      // 3. Complete Step 1 -> verify "$ 4\,\text{m}$" rendered as KaTeX without raw '$', then pass L2
      await page.getByTestId("step-answer-input").fill("4");
      await page.getByTestId("step-submit-btn").click();
      const row1 = page.getByTestId("step-completed-row-1");
      await expect(row1).toBeVisible();
      await expect(row1.locator(".katex")).toBeVisible();
      await expect(row1).not.toContainText("$");

      await page.getByTestId("step-answer-input").fill("0.5");
      await page.getByTestId("step-submit-btn").click();
      await expect(page.getByTestId("step-start-l2-btn")).toBeVisible();
      await page.getByTestId("step-start-l2-btn").click();

      await page.getByTestId("step-l2-cbm-certain").click();
      await page.getByTestId("step-answer-input").fill("4");
      await page.getByTestId("step-submit-btn").click();
      await page.getByTestId("step-l2-cbm-certain").click();
      await page.getByTestId("step-answer-input").fill("0.5");
      await page.getByTestId("step-submit-btn").click();

      await expect(page.getByTestId("step-post-l2-actions")).toBeVisible();
      await assertVisualCombo(page, combo.theme, combo.width, `${combo.tag}-post-l2`);
      await saveShot(page, `stage-post-l2-${combo.tag}.png`);

      // 4. Pacing drawer 4 strategy cards
      await page.getByTestId("cockpit-pacing-btn").click();
      await expect(page.getByTestId("curriculum-pacing-drawer")).toBeVisible();
      await expect(page.getByTestId("pacing-school-unit-select")).toBeVisible();
      await page.getByTestId("pacing-school-unit-select").selectOption("u02");
      await page.getByTestId("pacing-goal-exam_sprint").click();
      await page.getByTestId("pacing-exam-date-input").fill("2027-06-07");
      await expect(page.getByTestId("pacing-exam-countdown")).toBeVisible();

      expect(
        capturedPacingUpdates.some((u) => u.current_school_unit_id === "u02"),
      ).toBe(true);
      expect(
        capturedPacingUpdates.some((u) => u.target_exam_date === "2027-06-07"),
      ).toBe(true);

      await assertVisualCombo(page, combo.theme, combo.width, `${combo.tag}-pacing`);
      await saveShot(page, `stage-pacing-${combo.tag}.png`);

      guards.assertClean(combo.tag);
      await context.close();
    });
  }
});
