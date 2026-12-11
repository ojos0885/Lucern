import { expect, test, type Page } from "@playwright/test";
import { mockUiRuntime } from "./fixtures/ui-runtime";

const PATH_MATH = "path_direct_h_math";
const KC_MATH = "h_math.u01.t01.s1";
const PATH_CHEM = "path_direct_h_chem";
const KC_CHEM = "h_chem.u02.t03.s1";

function jsonOk(body: unknown, status = 200) {
  return {
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  };
}

function makeTopic(pathId: string, subjectId: string, name: string, kcId: string, kcName: string) {
  return {
    path_id: pathId,
    name,
    atlas_subject_id: subjectId,
    grade_band: "senior_high",
    placement_completed: true,
    session_count: 0,
    path_revision: 1,
    updated_at: 1700000000,
    metadata: {
      path_id: pathId,
      goal: name,
      description: "",
      emoji: "",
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
      knowledge_point_id: kcId,
      knowledge_point_name: kcName,
      knowledge_point_type: "concept",
      status: "learning",
      gate: "quantitative",
      mastery: 0.3,
      threshold: 0.85,
      reason: "",
      forgetting_risk: 0.1,
      pending_prompt: "",
      session_id: "",
    },
    map: {
      name,
      counts: { mastered: 0, learning: 1, new: 0, total: 1 },
      due_reviews: 0,
      complete: false,
      modules: [
        {
          id: "u01",
          name: "Unit 1",
          objective: name,
          order: 1,
          mastered: 0,
          total: 1,
          knowledge_points: [
            {
              id: kcId,
              name: kcName,
              type: "concept",
              status: "learning",
              mastery: 0.3,
              prerequisite_ids: [],
              topic_source_ids: [],
              override_note: "",
              deferred: false,
              decay_warning: false,
              review_lapse_streak: 0,
            },
          ],
        },
      ],
    },
  };
}

async function installDirectLinkMocks(page: Page) {
  const mathTopic = makeTopic(PATH_MATH, "h_math", "高中数学", KC_MATH, "集合确定性与互异性");
  const chemTopic = makeTopic(PATH_CHEM, "h_chem", "高中化学", KC_CHEM, "物质的量与摩尔质量");

  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const pathname = url.pathname;
    const method = req.method();

    if (pathname === `/api/mastery-paths/topics/${PATH_MATH}` && method === "GET") {
      return route.fulfill(jsonOk(mathTopic));
    }
    if (pathname === `/api/mastery-paths/topics/${PATH_CHEM}` && method === "GET") {
      return route.fulfill(jsonOk(chemTopic));
    }
    if (pathname.endsWith("/sessions") && method === "GET") {
      return route.fulfill(jsonOk({ sessions: [] }));
    }
    if (pathname.endsWith("/ask-hint") && method === "GET") {
      return route.fulfill(jsonOk({ hint: "" }));
    }
    if (pathname.endsWith("/step-scaffold/start") && method === "POST") {
      const body = (req.postDataJSON() as { atlas_kc_id?: string } | null) ?? {};
      const isChem = pathname.includes(PATH_CHEM) || body.atlas_kc_id === KC_CHEM;
      const kcId = isChem ? KC_CHEM : KC_MATH;
      const kcName = isChem ? "物质的量与摩尔质量" : "集合确定性与互异性";
      return route.fulfill(
        jsonOk({
          session_id: `step_${kcId}`,
          path_id: isChem ? PATH_CHEM : PATH_MATH,
          problem_id: `prob_${kcId}`,
          atlas_kc_id: kcId,
          subject_id: isChem ? "h_chem" : "h_math",
          unit_id: "u01",
          kc_name_zh: kcName,
          mode: "L1",
          phase: "p4_l1_scaffold",
          discipline_family: isChem ? "chemistry" : "math",
          mastery_tier: "practiced_assisted",
          stem_zh: `直达闯关题目：${kcName}`,
          stem_en: `Direct practice: ${kcName}`,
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
              kc_id: kcId,
              prompt_zh: isChem ? "计算 2 mol 水的质量 (g)" : "判断元素是否满足互异性",
              prompt_en: "Solve step 1",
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
          visualizer_template_id: "",
          visualizer_html: "",
          diagram_svg: "",
        }),
      );
    }
    if (pathname === "/api/pedagogy/guidance-policy" && method === "GET") {
      return route.fulfill(jsonOk({}));
    }
    if (pathname.startsWith("/api/mastery-paths/topics/") && pathname.endsWith("/weekly-plan")) {
      return route.fulfill(jsonOk({ kaoyan_track: "all", kaoyan_pruned_kc_ids: [] }));
    }

    return route.fallback();
  });
}

test.describe("Track C: Direct-link practice session (/sessions/new?kc=...&stage=practice)", () => {
  test("supports direct-link launch, cross-subject switch, and page reload without topic-mismatch errors", async ({
    page,
    context,
  }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));

    await mockUiRuntime(context, { language: "zh", theme: "light" });
    await installDirectLinkMocks(page);

    // 1. Direct URL to h_math practice session
    await page.goto(
      `/learning/mastery/${PATH_MATH}/sessions/new?kc=${encodeURIComponent(KC_MATH)}&stage=practice`,
      { waitUntil: "domcontentloaded" },
    );
    const cardMath = page.getByTestId("step-scaffold-card");
    await expect(cardMath).toBeVisible({ timeout: 15_000 });
    await expect(cardMath).toContainText("集合确定性与互异性");
    await expect(page.getByText(/belongs to a different topic|属于另一个主题/i)).toHaveCount(0);

    // 2. Cross-subject direct-link switch to h_chem
    await page.goto(
      `/learning/mastery/${PATH_CHEM}/sessions/new?kc=${encodeURIComponent(KC_CHEM)}&stage=practice`,
      { waitUntil: "domcontentloaded" },
    );
    const cardChem = page.getByTestId("step-scaffold-card");
    await expect(cardChem).toBeVisible({ timeout: 15_000 });
    await expect(cardChem).toContainText("物质的量与摩尔质量");
    await expect(page.getByText(/belongs to a different topic|属于另一个主题/i)).toHaveCount(0);

    // 3. Reload on direct-link practice page keeps target KC active
    await page.reload({ waitUntil: "domcontentloaded" });
    await expect(page.getByTestId("step-scaffold-card")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId("step-scaffold-card")).toContainText("物质的量与摩尔质量");
    await expect(page.getByText(/belongs to a different topic|属于另一个主题/i)).toHaveCount(0);

    expect(pageErrors).toEqual([]);
  });
});
