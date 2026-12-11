import { mkdir } from "node:fs/promises";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

const SCREENSHOT_DIR =
  process.env.PHASE1_SCREENSHOT_DIR ||
  path.join(process.cwd(), "test-results", "phase1-shots");

const INTERNAL_TERM_RE =
  /\b(KST|BKT|FSRS|CBM|L0|L1|L2|univ_stem|sub_kc_id|dedicated_verified|check_[a-z0-9_]+|m0_foundation_gaps)\b/;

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
  let fsrsToCardCalls = 0;

  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });
  page.on("pageerror", (err) => {
    pageErrors.push(err.message);
  });
  page.on("request", (req) => {
    if (req.url().includes("/annotations/to-card")) {
      fsrsToCardCalls += 1;
    }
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
      expect(fsrsToCardCalls, `${label}: 0 FSRS pollution`).toBe(0);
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
      fg: bodyStyle.color,
      bg: bodyStyle.backgroundColor,
      text: document.body.innerText || "",
      nonCitationYellows,
    };
  });

  expect(metrics.docWidth, `${label}: no horizontal overflow`).toBeLessThanOrEqual(
    width + 1,
  );
  expect(metrics.fg, `${label}: fg !== bg`).not.toEqual(metrics.bg);
  expect(metrics.nonCitationYellows, `${label}: #FFDD00 exclusive`).toEqual([]);
  expect(metrics.text, `${label}: zero internal terms`).not.toMatch(
    INTERNAL_TERM_RE,
  );
}

async function installMockBackend(page: Page) {
  let stepPassed = false;
  let independentPassed = false;
  let studyGoal: "sync_class" | "exam_sprint" = "sync_class";
  const kcLinks: Array<Record<string, unknown>> = [];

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
            controls: { skills: true, mcp: true, partners: true, preferences: true, voice: true },
            starters: {},
          },
          learning: { hidden_features: [] },
        },
      });
    }
    if (pathname.endsWith("/mastery-paths/topics") && method === "GET") {
      return route.fulfill({ json: { topics: [] } });
    }
    if (pathname.endsWith("/stem-atlas/placement/start") && method === "POST") {
      return route.fulfill({
        json: {
          session_token: "tok_jchem_1",
          path_id: "",
          subject_id: "j_chem",
          completed: false,
          question_index: 1,
          min_questions: 1,
          max_questions: 1,
          current_item: {
            item_id: "place_q1",
            template_id: "tpl_jc_1",
            atlas_kc_id: "j_chem.u05.t01.s01",
            kc_name: "质量守恒定律",
            question_type: "choice",
            prompt: "下列现象能用质量守恒定律解释的是？",
            options: { A: "水结成冰", B: "铁丝在氧气中燃烧生成四氧化三铁" },
          },
        },
      });
    }
    if (pathname.endsWith("/stem-atlas/placement/answer") && method === "POST") {
      return route.fulfill({
        json: {
          session_token: "tok_jchem_1",
          completed: true,
          question_index: 2,
          min_questions: 1,
          max_questions: 1,
          consecutive_skips: 0,
          next_item: null,
        },
      });
    }
    if (pathname.endsWith("/stem-atlas/placement/commit") && method === "POST") {
      return route.fulfill({
        json: {
          path_id: "stem_j_chem_5min",
          subject_id: "j_chem",
          placement_completed: true,
          exempted_count: 1,
          m0_prereqs: [],
          starting_kp_id: "j_chem.u05.t01.s01",
          starting_kp_name: "质量守恒定律与方程式配平",
        },
      });
    }
    if (pathname === "/api/mastery-paths/topics/stem_j_chem_5min" && method === "GET") {
      return route.fulfill({
        json: {
          path_id: "stem_j_chem_5min",
          name: "初中化学",
          atlas_subject_id: "j_chem",
          grade_band: "junior_high",
          placement_completed: true,
          session_count: 1,
          path_revision: independentPassed ? 2 : 1,
          updated_at: 1700000000,
          metadata: {
            path_id: "stem_j_chem_5min",
            goal: "初中化学",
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
            knowledge_point_id: "j_chem.u05.t01.s01",
            knowledge_point_name: "质量守恒定律与方程式配平",
            knowledge_point_type: "procedure",
            status: independentPassed ? "mastered" : "learning",
            gate: "quantitative",
            mastery: independentPassed ? 0.92 : 0.35,
            threshold: 0.85,
            reason: "",
            forgetting_risk: 0.1,
            pending_prompt: "",
            session_id: "sess_5min_1",
          },
          map: {
            name: "初中化学",
            counts: {
              mastered: independentPassed ? 1 : 0,
              learning: independentPassed ? 0 : 1,
              new: 0,
              total: 1,
            },
            due_reviews: 0,
            complete: independentPassed,
            modules: [
              {
                id: "u05",
                name: "第五单元 化学方程式",
                objective: "理解质量守恒定律并能配平简单化学方程式",
                order: 5,
                mastered: independentPassed ? 1 : 0,
                total: 1,
                knowledge_points: [
                  {
                    id: "j_chem.u05.t01.s01",
                    name: "质量守恒定律与方程式配平",
                    type: "procedure",
                    prerequisite_ids: [],
                    topic_source_ids: [],
                    status: independentPassed ? "mastered" : "learning",
                    mastery: independentPassed ? 0.92 : 0.35,
                    mastery_source: "system",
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
          path_id: "stem_j_chem_5min",
          sessions: [
            {
              session_id: "sess_5min_1",
              title: "质量守恒定律与方程式配平",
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
      const body = (req.postDataJSON() ?? {}) as { mode?: string };
      const isL2 = body.mode === "L2";
      return route.fulfill({
        json: {
          session_id: isL2 ? "scaff_l2_1" : "scaff_l1_1",
          path_id: "stem_j_chem_5min",
          problem_id: isL2 ? "prob_jc_u05_2" : "prob_jc_u05_1",
          atlas_kc_id: "j_chem.u05.t01.s01",
          subject_id: "j_chem",
          unit_id: "u05",
          kc_name_zh: "高锰酸钾制取氧气配平",
          mode: isL2 ? "L2" : "L1",
          phase: isL2 ? "p5_l2_transfer" : "p4_l1_scaffold",
          discipline_family: "chemistry",
          mastery_tier: "practiced_assisted",
          stem_zh: isL2
            ? "氯酸钾在二氧化锰催化加热条件下分解：$2\\mathrm{KClO_3} \\xrightarrow{\\triangle} 2\\mathrm{KCl} + 3\\mathrm{O_2}\\uparrow$，等号左边共含多少个氧原子？"
            : "加热高锰酸钾制取氧气：$2\\mathrm{KMnO_4} \\xrightarrow{\\triangle} \\mathrm{K_2MnO_4} + \\mathrm{MnO_2} + \\mathrm{O_2}\\uparrow$，请完成分步演练。",
          stem_en: "",
          angle: isL2 ? "transfer" : "standard",
          unseen: isL2,
          explicit_worked_example_mode: false,
          can_use_hints: !isL2,
          cbm_required: isL2,
          current_step_index: 0,
          total_steps: 1,
          completed_step_ids: [],
          hint_levels_used: {},
          steps: [
            {
              step_id: isL2 ? "s_l2_1" : "s1",
              step_index: 1,
              kc_id: "j_chem.u05.t01.s01",
              prompt_zh: isL2 ? "等号左边共含多少个氧原子？" : "等号左边共含多少个氧原子？",
              prompt_en: "",
              answer_type: "numeric",
              options: [],
              quantity_kind: "default",
              enforce_target_unit: false,
              unit_suffix: null,
              completed: false,
              hint_level_used: 0,
              max_hints: isL2 ? 0 : 3,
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
    if (pathname.endsWith("/step-scaffold/scaff_l1_1/hint") && method === "POST") {
      return route.fulfill({
        json: {
          session_id: "scaff_l1_1",
          step_id: "s1",
          step_index: 1,
          level: 1,
          kind: "text_hint",
          prompt_zh: "1 个高锰酸钾微粒含 4 个氧原子，2 个共含 2×4 个。",
          prompt_en: "",
          sub_answer_type: "",
          sub_options: [],
          quantity_kind: "default",
          enforce_target_unit: false,
          unit_suffix: null,
          sub_answer_checked: null,
          sub_answer_correct: null,
          worked_step: null,
          why_zh: "",
          hint_level_used: 1,
          mastery_blocked: true,
        },
      });
    }
    if (pathname.endsWith("/step-scaffold/scaff_l1_1/submit") && method === "POST") {
      stepPassed = true;
      return route.fulfill({
        json: {
          session_id: "scaff_l1_1",
          step_id: "s1",
          step_index: 1,
          is_correct: true,
          sub_scaffold_correct: null,
          hint_level_used: 1,
          misconception_code: "",
          misconception_tag_zh: "",
          bridge_zh: "",
          bridge_en: "",
          feedback_zh: "",
          feedback_en: "",
          grading_tier: "numeric",
          next_step_index: 1,
          session_completed: true,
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
    if (pathname.endsWith("/step-scaffold/scaff_l2_1/submit") && method === "POST") {
      const body = (req.postDataJSON() ?? {}) as { confidence?: string };
      independentPassed = stepPassed && body.confidence === "certain";
      return route.fulfill({
        json: {
          session_id: "scaff_l2_1",
          step_id: "s_l2_1",
          step_index: 1,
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
          session_completed: true,
          independent_pass: independentPassed,
          mastery_updated: independentPassed,
          mastery_tier: independentPassed ? "provisional_mastered" : "practiced_assisted",
          verified_attempts_incremented: independentPassed,
          phase: "p5_l2_transfer",
          rollback_target_phase: "",
          rollback_step_index: null,
          confidence: body.confidence ?? null,
          cbm_quadrant: "calibrated_hit",
        },
      });
    }
    if (pathname.endsWith("/weekly-plan") && method === "GET") {
      return route.fulfill({
        json: {
          path_id: "stem_j_chem_5min",
          subject_id: "j_chem",
          week_start: "2026-12-01",
          study_goal: studyGoal,
          weekly_minutes_budget: 180,
          study_days_per_week: 5,
          daily_budget_minutes: 36,
          target_exam_date: null,
          current_school_unit_id: "u05",
          active_unfolded_tiers: ["A", "B"],
          overdue_cap_applied: true,
          deferred_overdue_count: 6,
          deferred_c_tier_kcs: [],
          burnout_rescheduled: true,
          burnout_notice_zh: "已为你平滑分配本周复习任务，先稳住最核心的知识点。",
          burnout_notice_en: "",
          days: [
            {
              day_index: 1,
              budget_minutes: 36,
              buckets: { new_min: 20, interleave_min: 10, delayed_min: 6 },
              m0_patch_kcs: [],
              new_lesson_kcs: ["j_chem.u05.t01.s01"],
              interleave_review_kcs: [],
              delayed_recall_kcs: [],
              unit_checkpoint_id: null,
            },
          ],
        },
      });
    }
    if (pathname.endsWith("/pacing-preferences") && method === "PUT") {
      studyGoal = "exam_sprint";
      return route.fulfill({
        json: {
          path_id: "stem_j_chem_5min",
          subject_id: "j_chem",
          week_start: "2026-12-01",
          study_goal: studyGoal,
          weekly_minutes_budget: 180,
          study_days_per_week: 5,
          daily_budget_minutes: 36,
          target_exam_date: null,
          current_school_unit_id: "u05",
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
    if (pathname.endsWith("/diagnosis") && method === "GET") {
      return route.fulfill({
        json: {
          subject_id: "j_chem",
          subject_name: "初中化学",
          grade_band: "junior_high",
          days: 30,
          kpis: {
            covered_kcs: independentPassed ? 1 : 0,
            total_kcs: 272,
            avg_mastery_pct: independentPassed ? 92 : 35,
            avg_r_pct: 95,
            independent_accuracy_pct: independentPassed ? 100 : 0,
            independent_graded: independentPassed ? 1 : 0,
            due_count: 0,
            unresolved_mistakes: 1,
            leech_count: 0,
          },
          modules: [
            {
              module_id: "u05",
              name: "第五单元 化学方程式",
              order: 5,
              total_kcs: 1,
              covered_kcs: 1,
              avg_mastery_pct: independentPassed ? 92 : 35,
              due_count: 0,
              unresolved_mistakes: 0,
              evidence_counts: {
                independent: independentPassed ? 1 : 0,
                pending: 0,
                hinted: 1,
                revealed: 0,
                unmastered: 0,
              },
              kcs: [],
            },
          ],
          top_misconceptions: [],
          prereq_root_causes: [],
          overconfident_top5: [
            {
              kc_id: "j_chem.u05.t01.s01",
              kc_name: "化学方程式气体沉淀符号",
              module_id: "u05",
              trap_count: 2,
              cbm_samples: 3,
              overconfident_rate: 0.67,
              last_trap_at: 1700000000,
              sample_entry_id: 12,
            },
          ],
        },
      });
    }
    if (pathname.endsWith("/stem-atlas/subjects/j_chem/outline") && method === "GET") {
      return route.fulfill({
        json: {
          subject_id: "j_chem",
          name_zh: "初中化学",
          name_en: "Junior High Chemistry",
          grade_band: "junior_high",
          discipline_family: "chemistry",
          schema_version: "stem_atlas_v2",
          curriculum_spine_zh: "质量守恒与化学方程式",
          total_units: 1,
          total_topics: 1,
          total_sub_kcs: 1,
          total_hours: 3,
          units: [
            {
              unit_id: "u05",
              module_id: "u05",
              semester_id: "9A",
              semester_order: 1,
              order: 5,
              name_zh: "第五单元 化学方程式",
              core_literacy_goals_zh: [],
              recommended_hours: 3,
              mandatory_experiments: [],
              prereq_units: [],
              successor_units: [],
              topics: [
                {
                  topic_id: "t01",
                  unit_id: "u05",
                  title_zh: "质量守恒定律",
                  textbook_section: "5.1",
                  est_minutes: 15,
                  tier: "A",
                  sub_kcs: [
                    {
                      sub_kc_id: "j_chem.u05.t01.s01",
                      name_zh: "质量守恒定律微粒解释",
                      kp_type: "concept",
                      tier: "A",
                      est_minutes: 6,
                      difficulty_tier: 2,
                      is_placement_anchor: true,
                      template_quality: "dedicated_verified",
                      prerequisite_ids: [],
                      soft_reference_ids: [],
                      mastery_tier: "provisional_mastered",
                    },
                  ],
                },
              ],
            },
          ],
        },
      });
    }
    if (pathname.endsWith("/kc-links") && method === "GET") {
      return route.fulfill({ json: { links: kcLinks } });
    }
    if (pathname.endsWith("/kc-links") && method === "POST") {
      const body = req.postDataJSON() as Record<string, unknown>;
      const created = {
        link_id: `link_${kcLinks.length + 1}`,
        material_id: "mat_chem_1",
        subject_id: body.subject_id || "j_chem",
        unit_id: body.unit_id || "u05",
        atlas_kc_id: body.atlas_kc_id || "j_chem.u05.t01.s01",
        kc_name_zh: body.kc_name_zh || "质量守恒定律微粒解释",
        locator_from: body.locator_from || 1,
        locator_to: body.locator_to || 1,
        label: body.label || "第1页",
        path_id: "stem_j_chem_5min",
        created_at: 1700000000,
        fsrs_polluted: false,
      };
      kcLinks.push(created);
      return route.fulfill({ json: created });
    }
    if (pathname === "/api/reading/workspaces/ws_chem" && method === "GET") {
      return route.fulfill({
        json: {
          workspace: {
            workspace_id: "ws_chem",
            title: "九年级化学教材",
            description: "质量守恒定律与化学方程式",
            active_material_id: "mat_chem_1",
            created_at: 1700000000,
            updated_at: 1700000000,
            tabs: [
              {
                material: {
                  material_id: "mat_chem_1",
                  content_id: "c_chem_1",
                  filename: "j_chem_u05.md",
                  title: "九年级化学上册 · 第五单元",
                  source_kind: "file",
                  source_url: "",
                  mime: "text/plain",
                  render_mode: "text",
                  cover_url: "",
                  duration_seconds: 0,
                  status: "ready",
                  progress: 100,
                  error_code: "",
                  error_detail: "",
                  created_at: 1700000000,
                  updated_at: 1700000000,
                  last_opened_at: 1700000000,
                  unit_count: 3,
                },
                tab_order: 0,
                pinned: true,
                opened: true,
                added_at: 1700000000,
              },
            ],
          },
          sessions: [],
        },
      });
    }
    if (pathname === "/api/reading/workspaces/ws_chem/sessions" && method === "GET") {
      return route.fulfill({ json: { sessions: [] } });
    }
    if (pathname.endsWith("/reading/materials/mat_chem_1") && method === "GET") {
      return route.fulfill({
        json: {
          material_id: "mat_chem_1",
          title: "九年级化学上册 · 第五单元",
          filename: "j_chem_u05.md",
          mime: "text/plain",
          render_mode: "text",
          content_format: "plain_text",
          unit: "page",
          unit_count: 3,
          has_raw_view: false,
          extractor: "text",
          byte_size: 256,
          char_count: 80,
          created_at: 1700000000,
          annotation_count: 0,
          revision: 1,
          outline: [],
          outline_text: "",
          unit_refs: [],
        },
      });
    }
    if (pathname.endsWith("/reading/materials/mat_chem_1/annotations") && method === "GET") {
      return route.fulfill({ json: [] });
    }
    if (pathname.endsWith("/reading/materials/mat_chem_1/media") && method === "GET") {
      return route.fulfill({ json: [] });
    }
    if (pathname.endsWith("/reading/materials/mat_chem_1/bookmarks") && method === "GET") {
      return route.fulfill({ json: { bookmarks: [] } });
    }
    if (pathname.endsWith("/reading/materials/mat_chem_1/section-span") && method === "GET") {
      return route.fulfill({ json: { span: null } });
    }
    if (pathname.includes("/reading/materials/mat_chem_1/units/") && method === "GET") {
      const unitMatch = pathname.match(/\/units\/(\d+)/);
      const locator = unitMatch ? Number(unitMatch[1]) : 1;
      return route.fulfill({
        json: {
          locator,
          unit: "page",
          text:
            locator === 1
              ? "质量守恒定律：化学反应前后原子的种类、数目和质量均不变。"
              : `第 ${locator} 页：化学方程式配平需满足反应前后各原子数目相等。`,
        },
      });
    }
    if (pathname.endsWith("/reading/materials/mat_chem_1/position") && method === "GET") {
      return route.fulfill({
        json: {
          locator: 1,
          source_anchor: "",
          percentage: 0.33,
          updated_at: 1700000000,
        },
      });
    }
    if (pathname.endsWith("/reading/materials/mat_chem_1/position") && method === "PUT") {
      const body = (req.postDataJSON() ?? {}) as Record<string, unknown>;
      return route.fulfill({
        json: {
          locator: typeof body.locator === "number" ? body.locator : 1,
          source_anchor: typeof body.source_anchor === "string" ? body.source_anchor : "",
          percentage: typeof body.percentage === "number" ? body.percentage : 0.33,
          updated_at: 1700000001,
        },
      });
    }
    if (pathname.endsWith("/reading/extensions") && method === "GET") {
      return route.fulfill({ json: [] });
    }
    if (pathname.includes("/ask-hint") && method === "GET") {
      return route.fulfill({ json: { hint: "" } });
    }
    if (pathname.includes("/history") && method === "GET") {
      return route.fulfill({
        json: { items: [], session_runs: [], next_cursor: null, has_more: false, unavailable_workspaces: [] },
      });
    }
    if (
      (pathname === "/api/sessions/sess_5min_1" ||
        pathname === "/api/sessions/read_1") &&
      method === "GET"
    ) {
      const sessionId = pathname.split("/").pop() || "sess_5min_1";
      return route.fulfill({
        json: {
          session_id: sessionId,
          id: sessionId,
          messages: [],
        },
      });
    }
    return route.fulfill({ json: {} });
  });
}

test.describe("Phase 1 New-User 5-Min Pure-Pedagogy E2E (4-Combo Visual Matrix)", () => {
  for (const combo of [
    { theme: "light" as const, width: 1440, height: 900, file: "5min-flow-1440-light.png" },
    { theme: "dark" as const, width: 1440, height: 900, file: "5min-flow-1440-dark.png" },
    { theme: "light" as const, width: 390, height: 844, file: "5min-flow-390-light.png" },
    { theme: "dark" as const, width: 390, height: 844, file: "5min-flow-390-dark.png" },
  ]) {
    test(`5-min flow @ ${combo.width}px ${combo.theme}`, async ({ browser }) => {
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
      if (process.env.PW_MOCK_BACKEND !== "0") {
        await installMockBackend(page);
      }

      // 1. Subject Catalog incl. j_chem -> Placement w/ CBM
      await page.goto("/learning/new", { waitUntil: "domcontentloaded" });
      await expect(page.getByTestId("stem-subject-card-j_chem")).toBeVisible();
      await page.getByTestId("stem-subject-launch-j_chem").click();
      await page.getByTestId("stem-placement-start-btn").click();
      await expect(page.getByTestId("placement-cbm-confidence")).toBeVisible();
      await page.getByTestId("stem-placement-option-B").click();
      await page.getByTestId("placement-cbm-confidence-certain").click();
      await page.getByTestId("stem-placement-submit-item-btn").click();
      await page.getByTestId("stem-placement-done-btn").click();

      // 2. Classroom Cockpit + StepScaffoldCard (L1 w/ Hint 1 -> L2 w/ CBM)
      await page.goto("/learning/mastery/stem_j_chem_5min/sessions/sess_5min_1", {
        waitUntil: "domcontentloaded",
      });
      await expect(page.getByTestId("subject-cockpit-bar")).toBeVisible();
      await page.getByTestId("launch-step-scaffold-btn").click();
      await expect(page.getByTestId("step-scaffold-card")).toBeVisible();
      await expect(page.getByTestId("step-scaffold-progress")).toContainText("1 / 1");
      await page.getByTestId("step-hint-btn").click();
      await expect(page.getByTestId("step-hint-panel-level-1")).toBeVisible();
      await page.getByTestId("step-answer-input").fill("8");
      await page.getByTestId("step-submit-btn").click();
      await expect(page.getByTestId("step-scaffold-completed-banner")).toBeVisible();

      // Transition L1 -> L2 Independent Check with CBM certainty
      await page.getByTestId("step-start-l2-btn").click();
      await expect(page.getByTestId("phase-dot-p5_l2_transfer")).toHaveAttribute(
        "aria-current",
        "step",
      );
      await expect(page.getByTestId("step-l2-cbm")).toBeVisible();
      await page.getByTestId("step-l2-cbm-certain").click();
      await page.getByTestId("step-answer-input").fill("6");
      await page.getByTestId("step-submit-btn").click();
      await expect(page.getByTestId("step-scaffold-completed-banner")).toContainText(
        "已独立通过检验",
      );

      // Pacing drawer check (zero raw KC IDs)
      await page.getByTestId("cockpit-pacing-btn").click();
      await expect(page.getByTestId("curriculum-pacing-drawer")).toBeVisible();
      await expect(page.getByTestId("curriculum-pacing-drawer")).not.toContainText(
        "j_chem.u05",
      );
      await page.getByTestId("pacing-goal-exam_sprint").click();
      await page.keyboard.press("Escape");

      // Diagnosis real-time update (0 reload)
      await page.getByTestId("cockpit-tab-diagnosis").click();
      const diagnosisPanel = page.getByTestId("subject-diagnosis-panel");
      await expect(diagnosisPanel).toBeVisible();
      await expect(diagnosisPanel).toContainText("92%");
      await expect(page.getByTestId("overconfident-blind-spots-card")).toBeVisible();

      await assertVisualCombo(page, combo.theme, combo.width, combo.file);
      await saveShot(page, combo.file);

      // Reader Textbook KC Bridge check (preserves #FFDD00 quote highlight & 0 FSRS pollution)
      await page.goto(
        "/learning/reading/ws_chem/sessions/read_1?material=mat_chem_1&unit=1&quote=%E6%95%B0%E7%9B%AE%E5%92%8C%E8%B4%A8%E9%87%8F%E5%9D%87%E4%B8%8D%E5%8F%98",
        {
          waitUntil: "domcontentloaded",
        },
      );
      const bridgeTrigger = page.getByTestId("textbook-kc-bridge-trigger");
      await expect(bridgeTrigger).toBeVisible();

      const quoteMark = page.locator('mark[data-quote-highlight="true"]');
      await expect(quoteMark).toBeVisible();
      await expect
        .poll(() =>
          quoteMark.evaluate((el) => getComputedStyle(el).backgroundColor),
        )
        .toMatch(/rgba?\(255,\s*221,\s*0/);

      await bridgeTrigger.click();
      await expect(page.getByTestId("textbook-kc-bridge-popover")).toBeVisible();
      await page.getByTestId("bridge-save-btn").click();
      await expect(page.getByTestId("bridge-link-item-link_1")).toBeVisible();
      await page.keyboard.press("Escape");

      // Navigate away to page 2, then jump back via bridge-jump-link_1 and assert #FFDD00 highlight preserved
      await expect(page.locator('[data-reader-unit="1"]')).toBeVisible();
      await page
        .locator('button[aria-label*="下一页"], button[aria-label*="Next"]')
        .first()
        .click();
      await expect(page.locator('[data-reader-unit="2"]')).toBeVisible();

      await bridgeTrigger.click();
      await expect(page.getByTestId("bridge-jump-link_1")).toBeVisible();
      await page.getByTestId("bridge-jump-link_1").click();
      await expect(page.locator('[data-reader-unit="1"]')).toBeVisible();
      await expect(quoteMark).toBeVisible();

      await assertVisualCombo(
        page,
        combo.theme,
        combo.width,
        `${combo.file}-reading`,
      );

      guards.assertClean(combo.file);
      await context.close();
    });
  }
});
