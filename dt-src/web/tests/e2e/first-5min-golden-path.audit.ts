import { expect, test, type Page } from "@playwright/test";
import { mockUiRuntime } from "./fixtures/ui-runtime";

const PATH_ID = "topic_golden_phys_5min";
const SESSION_ID = "sess_golden_5min_1";
const PRIMARY_KP_ID = "hs_phys_newton2";

const INTERNAL_LEAK_RE = /\b(FSRS|BKT|num_ctx|token_estimate|prompt_tokens)\b/i;

function jsonOk(body: unknown, status = 200) {
  return {
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  };
}

async function assertCleanKatexDom(page: Page, stage: string) {
  const katexErrors = await page.locator(".katex-error").count();
  expect(katexErrors, `${stage}: .katex-error count`).toBe(0);
}

async function assertNoHorizontalOverflow(page: Page, stage: string) {
  const overflow = await page.evaluate(() => {
    const doc = document.documentElement;
    return doc.scrollWidth - doc.clientWidth;
  });
  expect(overflow, `${stage}: horizontal overflow`).toBeLessThanOrEqual(2);
}

async function assertZeroInternalLeaks(page: Page, stage: string) {
  const text = await page.evaluate(() => document.body?.innerText || "");
  expect(text.trim().length, `${stage}: non-empty page`).toBeGreaterThan(20);
  const match = text.match(INTERNAL_LEAK_RE);
  expect(match, `${stage}: internal term leak`).toBeNull();
}

async function installGoldenPathMocks(page: Page) {
  const pinnedHighlights: Array<{
    id: string;
    kind: "note";
    title: string;
    prompt: string;
    body: string;
    revision: number;
    updated_at: number;
    source_count: number;
    metadata: Record<string, string | number | boolean | null>;
  }> = [];

  await page.routeWebSocket("**/ws*", (ws) => {
    ws.onMessage(() => {});
  });

  const effectiveProfile = {
    initialized: true,
    cognitive_band: "foundational",
    sub_band: "senior_high",
    focus_spoiler_lock: false,
    auto_adapt_mastery: true,
    has_workspace_override: false,
    source_scope: "default",
    worldview_id: "default",
    feynman_rhythm: "standard",
    one_bite_rhythm: "standard",
  };

  const topicDetail = {
    path_id: PATH_ID,
    name: "高中物理 · 力学与牛顿定律",
    atlas_subject_id: "hs_physics",
    grade_band: "senior_high",
    placement_completed: true,
    session_count: 1,
    path_revision: 1,
    updated_at: 1700000000,
    metadata: {
      path_id: PATH_ID,
      goal: "掌握牛顿第二定律与斜面正交分解",
      description: "",
      emoji: "⚡",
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
      knowledge_point_id: PRIMARY_KP_ID,
      knowledge_point_name: "牛顿第二定律与正交分解",
      knowledge_point_type: "concept",
      status: "learning",
      gate: "quantitative",
      mastery: 0.42,
      threshold: 0.85,
      reason: "",
      forgetting_risk: 0.2,
      pending_prompt: "",
      session_id: SESSION_ID,
    },
    map: {
      name: "高中物理 · 力学与牛顿定律",
      counts: {
        mastered: 1,
        learning: 1,
        new: 1,
        total: 3,
      },
      due_reviews: 0,
      complete: false,
      modules: [
        {
          id: "unit_vec",
          name: "受力分析与矢量",
          objective: "能够独立画出光滑斜面与粗糙斜面的受力图",
          order: 1,
          mastered: 1,
          total: 1,
          knowledge_points: [
            {
              id: "hs_phys_force_vector",
              name: "力的合成与正交分解基础",
              type: "concept",
              prerequisite_ids: [],
              topic_source_ids: [],
              status: "mastered",
              mastery: 0.9,
              mastery_source: "system",
              override_note: "",
            },
          ],
        },
        {
          id: "unit_dyn",
          name: "牛顿运动定律",
          objective: "熟练应用牛顿第二定律完成正交分解列方程",
          order: 2,
          mastered: 0,
          total: 1,
          knowledge_points: [
            {
              id: PRIMARY_KP_ID,
              name: "牛顿第二定律与正交分解",
              type: "concept",
              prerequisite_ids: ["hs_phys_force_vector"],
              topic_source_ids: [],
              status: "learning",
              mastery: 0.42,
              mastery_source: "system",
              override_note: "",
            },
          ],
        },
        {
          id: "unit_energy",
          name: "机械能与守恒",
          objective: "掌握功的计算与动能定理",
          order: 3,
          mastered: 0,
          total: 1,
          knowledge_points: [
            {
              id: "hs_phys_work_energy",
              name: "动能定理与能量守恒",
              type: "procedure",
              prerequisite_ids: [PRIMARY_KP_ID],
              topic_source_ids: [],
              status: "new",
              mastery: 0,
              mastery_source: "system",
              override_note: "",
            },
          ],
        },
      ],
    },
  };

  const crossBridgeObj = {
    bridge_id: "bridge_math_trig",
    source_kc_id: "math_trig_ratio",
    target_subject_id: "hs_math",
    target_subject_name_zh: "高中数学",
    target_kc_id: PRIMARY_KP_ID,
    target_kc_name_zh: "锐角三角函数正余弦投影",
    relation_zh: "斜面正交分解需要正弦与余弦三角函数投影",
  };

  const knowledgeMapPayload = {
    path_id: PATH_ID,
    source_kind: "stem_atlas_v2",
    subject_id: "hs_physics",
    title_zh: "高中物理 · 力学与牛顿定律",
    overall_mastery_pct: 38,
    state_summary: {
      verified: 1,
      learning: 1,
      review_due: 0,
      unseen: 1,
    },
    current_focus: {
      unit_id: "unit_dyn",
      topic_id: "topic_newton",
      sub_kc_id: PRIMARY_KP_ID,
      reason_zh: "先修受力分解已完成，当前进入牛顿第二定律正交分解精讲",
    },
    units: [
      {
        unit_id: "unit_vec",
        order: 1,
        layer: 0,
        column_hint: 0,
        name_zh: "受力分析与矢量",
        core_literacy_goals_zh: ["能够独立画出光滑斜面与粗糙斜面的受力图。"],
        mandatory_experiments: ["探究求合力的方法"],
        prereq_units: [],
        successor_units: ["unit_dyn"],
        segment_counts: { verified: 1, learning: 0, review_due: 0, unseen: 0 },
        topics: [
          {
            topic_id: "topic_vec",
            unit_id: "unit_vec",
            title_zh: "力的合成与分解",
            textbook_section: "§3.4",
            est_minutes: 15,
            prereq_topic_ids: [],
            prereq_badge: "completed",
            sub_kcs: [
              {
                sub_kc_id: "hs_phys_force_vector",
                name_zh: "力的合成与正交分解基础",
                kp_type: "concept",
                tier: "A",
                est_minutes: 15,
                raw_state: "verified",
                ui_state: "verified",
                familiar_progress: 1,
                prerequisite_ids: [],
                priority_consolidate: false,
                fire_implicitly_refreshed: true,
                whiteboard_ready: true,
                cross_subject_bridges: [crossBridgeObj],
              },
            ],
          },
        ],
      },
      {
        unit_id: "unit_dyn",
        order: 2,
        layer: 1,
        column_hint: 0,
        name_zh: "牛顿运动定律",
        core_literacy_goals_zh: [
          "理解加速度与合外力的瞬时对应关系，熟练完成正交分解列方程。",
        ],
        mandatory_experiments: ["探究加速度与力、质量的关系"],
        prereq_units: ["unit_vec"],
        successor_units: ["unit_energy"],
        segment_counts: { verified: 0, learning: 1, review_due: 0, unseen: 0 },
        topics: [
          {
            topic_id: "topic_newton",
            unit_id: "unit_dyn",
            title_zh: "牛顿第二定律应用",
            textbook_section: "§4.2",
            est_minutes: 20,
            prereq_topic_ids: ["topic_vec"],
            prereq_badge: "current_focus",
            sub_kcs: [
              {
                sub_kc_id: PRIMARY_KP_ID,
                name_zh: "牛顿第二定律与正交分解",
                kp_type: "concept",
                tier: "A",
                est_minutes: 20,
                raw_state: "practicing",
                ui_state: "learning",
                familiar_progress: 0.42,
                prerequisite_ids: ["hs_phys_force_vector"],
                priority_consolidate: false,
                fire_implicitly_refreshed: false,
                whiteboard_ready: true,
                cross_subject_bridges: [crossBridgeObj],
              },
            ],
          },
        ],
      },
      {
        unit_id: "unit_energy",
        order: 3,
        layer: 2,
        column_hint: 0,
        name_zh: "机械能与守恒",
        core_literacy_goals_zh: ["掌握功的计算与动能定理。"],
        mandatory_experiments: ["验证机械能守恒定律"],
        prereq_units: ["unit_dyn"],
        successor_units: [],
        segment_counts: { verified: 0, learning: 0, review_due: 0, unseen: 1 },
        topics: [
          {
            topic_id: "topic_energy",
            unit_id: "unit_energy",
            title_zh: "动能定理",
            textbook_section: "§7.3",
            est_minutes: 25,
            prereq_topic_ids: ["topic_newton"],
            prereq_badge: "next_unlock",
            sub_kcs: [
              {
                sub_kc_id: "hs_phys_work_energy",
                name_zh: "动能定理与能量守恒",
                kp_type: "procedure",
                tier: "A",
                est_minutes: 25,
                raw_state: "unseen",
                ui_state: "unseen",
                familiar_progress: 0,
                prerequisite_ids: [PRIMARY_KP_ID],
                priority_consolidate: false,
                fire_implicitly_refreshed: false,
                whiteboard_ready: true,
                cross_subject_bridges: [],
              },
            ],
          },
        ],
      },
    ],
    star_map_edges: [
      { from_unit_id: "unit_vec", to_unit_id: "unit_dyn", edge_kind: "hard_prereq" },
      { from_unit_id: "unit_dyn", to_unit_id: "unit_energy", edge_kind: "hard_prereq" },
    ],
    cross_subject_bridges: [crossBridgeObj],
  };

  const weeklyPlanV2 = {
    path_id: PATH_ID,
    subject_id: "hs_physics",
    week_start: "2026-12-07",
    study_goal: "sync_class",
    weekly_minutes_budget: 240,
    study_days_per_week: 5,
    daily_budget_minutes: 45,
    target_exam_date: null,
    current_school_unit_id: "unit_dyn",
    active_unfolded_tiers: ["A", "B"],
    overdue_cap_applied: false,
    deferred_overdue_count: 0,
    deferred_c_tier_kcs: [],
    burnout_rescheduled: false,
    burnout_notice_zh: "",
    burnout_notice_en: "",
    kpi_summary: {
      plan_progress_pct: 38,
      exam_countdown_days: 21,
      weekly_days: 5,
      weekly_minutes: 240,
      today_done_count: 0,
      today_total_count: 2,
      today_remaining_minutes: 35,
      fire_saved_reviews_7d: 6,
    },
    today_iso: "2026-12-07",
    five_phase_milestones: [
      { phase_index: 1, label_zh: "打底前置", status: "done", target_date: "2026-12-05" },
      { phase_index: 2, label_zh: "白板精讲", status: "current", target_date: "2026-12-10" },
      { phase_index: 3, label_zh: "闯关巩固", status: "pending", target_date: "2026-12-14" },
      { phase_index: 4, label_zh: "跨章串联", status: "pending", target_date: "2026-12-20" },
      { phase_index: 5, label_zh: "考前冲刺", status: "pending", target_date: "2026-12-28" },
    ],
    gantt_stages: [
      {
        stage_id: "stg_1",
        unit_id: "unit_vec",
        label_zh: "受力与矢量分解",
        start_date: "2026-12-01",
        end_date: "2026-12-06",
        progress_pct: 100,
        status: "completed",
      },
      {
        stage_id: "stg_2",
        unit_id: "unit_dyn",
        label_zh: "牛顿运动定律",
        start_date: "2026-12-07",
        end_date: "2026-12-16",
        progress_pct: 42,
        status: "active",
      },
      {
        stage_id: "stg_3",
        unit_id: "unit_energy",
        label_zh: "能量与动量综合",
        start_date: "2026-12-17",
        end_date: "2026-12-28",
        progress_pct: 0,
        status: "upcoming",
      },
    ],
    days: [
      {
        day_index: 0,
        iso_date: "2026-12-07",
        weekday_slot: "mon",
        is_today: true,
        budget_minutes: 45,
        buckets: { new_lesson: 1, interleave_review: 1 },
        m0_patch_kcs: [],
        new_lesson_kcs: [PRIMARY_KP_ID],
        interleave_review_kcs: ["hs_phys_force_vector"],
        delayed_recall_kcs: [],
        unit_checkpoint_id: null,
        why_scheduled_zh: "周一下午优先巩固牛顿第二定律正交分解，为后续斜面综合题扫清前置障碍。",
        why_scheduled_en: "Prioritize Newton's second law before incline synthesis.",
        tasks: [
          {
            task_id: "task_mon_1",
            kp_id: PRIMARY_KP_ID,
            title_zh: "牛顿第二定律与正交分解",
            bucket: "new_lesson",
            tag_zh: "新课精讲",
            est_minutes: 20,
            quadrant: "core_new",
            retention_pct: null,
            recommended_action: "learn_whiteboard",
            action_href: `/learning/mastery/${PATH_ID}/sessions/${SESSION_ID}?kc=${PRIMARY_KP_ID}&stage=learn`,
            completed: false,
          },
          {
            task_id: "task_mon_2",
            kp_id: "hs_phys_force_vector",
            title_zh: "矢量投影辨析变式",
            bucket: "interleave_review",
            tag_zh: "交错复盘",
            est_minutes: 15,
            quadrant: "high_yield_decaying",
            retention_pct: 86,
            recommended_action: "zen_practice",
            action_href: `/learning/mastery/${PATH_ID}/sessions/${SESSION_ID}?kc=hs_phys_force_vector&stage=practice`,
            completed: false,
          },
        ],
      },
      {
        day_index: 1,
        iso_date: "2026-12-08",
        weekday_slot: "tue",
        is_today: false,
        budget_minutes: 45,
        buckets: { new_lesson: 1 },
        m0_patch_kcs: [],
        new_lesson_kcs: ["hs_phys_work_energy"],
        interleave_review_kcs: [],
        delayed_recall_kcs: [],
        unit_checkpoint_id: null,
        why_scheduled_zh: "衔接动力学实验。",
        why_scheduled_en: "Bridge to dynamics lab.",
        tasks: [
          {
            task_id: "task_tue_1",
            kp_id: "hs_phys_work_energy",
            title_zh: "动能定理初探",
            bucket: "new_lesson",
            tag_zh: "新课精讲",
            est_minutes: 25,
            quadrant: "core_new",
            retention_pct: null,
            recommended_action: "learn_whiteboard",
            action_href: `/learning/mastery/${PATH_ID}/sessions/${SESSION_ID}?kc=hs_phys_work_energy&stage=learn`,
            completed: false,
          },
        ],
      },
      {
        day_index: 2,
        iso_date: "2026-12-09",
        weekday_slot: "wed",
        is_today: false,
        budget_minutes: 45,
        buckets: {},
        m0_patch_kcs: [],
        new_lesson_kcs: [],
        interleave_review_kcs: [],
        delayed_recall_kcs: [],
        unit_checkpoint_id: null,
        why_scheduled_zh: "巩固练习日。",
        why_scheduled_en: "Consolidation day.",
        tasks: [],
      },
      {
        day_index: 3,
        iso_date: "2026-12-10",
        weekday_slot: "thu",
        is_today: false,
        budget_minutes: 45,
        buckets: {},
        m0_patch_kcs: [],
        new_lesson_kcs: [],
        interleave_review_kcs: [],
        delayed_recall_kcs: [],
        unit_checkpoint_id: null,
        why_scheduled_zh: "错因回访日。",
        why_scheduled_en: "Review day.",
        tasks: [],
      },
      {
        day_index: 4,
        iso_date: "2026-12-11",
        weekday_slot: "fri",
        is_today: false,
        budget_minutes: 45,
        buckets: {},
        m0_patch_kcs: [],
        new_lesson_kcs: [],
        interleave_review_kcs: [],
        delayed_recall_kcs: [],
        unit_checkpoint_id: null,
        why_scheduled_zh: "阶段整理日。",
        why_scheduled_en: "Weekly summary.",
        tasks: [],
      },
      {
        day_index: 5,
        iso_date: "2026-12-12",
        weekday_slot: "weekend",
        is_today: false,
        budget_minutes: 0,
        buckets: {},
        m0_patch_kcs: [],
        new_lesson_kcs: [],
        interleave_review_kcs: [],
        delayed_recall_kcs: [],
        unit_checkpoint_id: null,
        why_scheduled_zh: "周末留白缓冲日。",
        why_scheduled_en: "Weekend buffer.",
        tasks: [],
      },
    ],
  };

  const whiteboardDeck = {
    schema_version: 1,
    deck_id: "deck_golden_newton2",
    path_id: PATH_ID,
    kp_id: PRIMARY_KP_ID,
    topic_id: "topic_newton",
    subject_id: "hs_physics",
    source_mode: "offline_s2d_a3",
    total_frames: 2,
    estimated_minutes: 6,
    familiar_progress: 0.4,
    frames: [
      {
        frame_id: "frame_1",
        frame_index: 0,
        lesson_phase: "p1_hook",
        keypoint_zh: "合外力决定加速度的瞬时方向：F_合 = m·a",
        blocks: [
          {
            id: "blk_heading_1",
            kind: "concept_heading",
            title: "合外力与加速度的因果解剖",
            subtitle: "为什么先画受力图，再沿着运动方向正交分解？",
          },
          {
            id: "blk_anatomy_1",
            kind: "micro_chart",
            chart_type: "formula_anatomy_card",
            title_zh: "牛顿第二定律公式结构卡",
            downloadable: true,
            pinnable: true,
            normalized_spec: {
              kind: "formula_anatomy_card",
              title_zh: "牛顿第二定律公式结构卡",
              intuition_one_liner_zh: "矢量合外力决定瞬时加速度，质量代表改变状态的惯性阻力。",
              hero_formula_latex: "\\vec{F}_{\\text{合}} = m\\vec{a}",
              symbol_breakdowns: [
                {
                  symbol_latex: "\\vec{F}_{\\text{合}}",
                  role_label_zh: "驱动源 · 合外力",
                  explanation_zh: "所有外力在研究方向上的矢量代数和",
                  semantic_tone: "focal",
                },
                {
                  symbol_latex: "m",
                  role_label_zh: "惯性尺度 · 质量",
                  explanation_zh: "比例系数，仅取决于物体本身",
                  semantic_tone: "info",
                },
                {
                  symbol_latex: "\\vec{a}",
                  role_label_zh: "响应结果 · 加速度",
                  explanation_zh: "与合外力严格同向且瞬时同步",
                  semantic_tone: "ok",
                },
              ],
              top_trap: {
                misconception_code: "MISS_NORMAL_COMPONENT",
                trap_zh: "斜面分解时常把重力分力误写为 mg cos θ。",
                counterexample_zh: "沿斜面下滑分力应为 mg sin θ。",
              },
              prev_next_bridge_zh: "前置受力合成 → 后续动能定理积分",
            },
          },
        ],
        narration: {
          tts_fallback_mode: "silent_timer",
          spoken_narration_zh: "牛顿第二定律说明合外力决定加速度。",
          duration_ms: 6000,
          captions: [
            {
              cue_id: "cue_1",
              block_id: "blk_anatomy_1",
              start_ms: 0,
              end_ms: 6000,
              text: "合外力与加速度严格同向且瞬时对应。",
            },
          ],
        },
        quick_check: null,
      },
      {
        frame_id: "frame_2",
        frame_index: 1,
        lesson_phase: "p2_build",
        keypoint_zh: "沿斜面正交分解：沿斜面取 F_合 = mg sin θ - f",
        blocks: [
          {
            id: "blk_heading_2",
            kind: "concept_heading",
            title: "光滑斜面加速下滑速算",
            subtitle: "30° 光滑斜面上的自由滑块",
          },
          {
            id: "blk_check_anchor",
            kind: "quick_check_anchor",
            check_id: "qc_incline_1",
            prompt: "物体在倾角 30° 的光滑斜面上静止释放，若 g = 10 m/s²，加速度 a 是多少？",
          },
        ],
        narration: {
          tts_fallback_mode: "silent_timer",
          spoken_narration_zh: "光滑斜面没有摩擦力，沿斜面分力为 mg sin 30度。",
          duration_ms: 5000,
          captions: [
            {
              cue_id: "cue_2",
              block_id: "blk_check_anchor",
              start_ms: 0,
              end_ms: 5000,
              text: "代入 sin 30° = 0.5 即可求得加速度。",
            },
          ],
        },
        quick_check: {
          check_id: "qc_incline_1",
          kc_id: PRIMARY_KP_ID,
          question_zh: "物体在倾角 30° 光滑斜面上释放（g=10 m/s²），求加速度 a（m/s²）？",
          expected_answer_canonical: "5",
          accepted_variants: ["5", "5 m/s^2", "5m/s^2"],
          praise_zh: "精准！a = g sin 30° = 5 m/s²。",
          anchor_frame_id: "frame_2",
          anchor_block_id: "blk_check_anchor",
        },
      },
    ],
  };

  const stepScaffoldSession = {
    session_id: "scaffold_golden_1",
    path_id: PATH_ID,
    problem_id: "prob_newton_incline_1",
    atlas_kc_id: PRIMARY_KP_ID,
    subject_id: "hs_physics",
    unit_id: "unit_dyn",
    kc_name_zh: "牛顿第二定律与正交分解",
    mode: "L1",
    phase: "p4_l1_scaffold",
    discipline_family: "physics",
    mastery_tier: "practiced_assisted",
    stem_zh: "质量 m = 2 kg 的物块在倾角 θ = 30° 的光滑斜面上静止释放（g = 10 m/s²），求沿斜面加速度 $a$。",
    stem_en: "A 2 kg block is released on a smooth 30° incline (g = 10 m/s²). Find acceleration a.",
    angle: "正交分解",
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
        step_id: "step_1",
        step_index: 0,
        kc_id: PRIMARY_KP_ID,
        prompt_zh: "写出沿斜面向下的合外力表达式。",
        prompt_en: "Write the net force along the incline.",
        answer_type: "symbolic",
        options: [],
        quantity_kind: "default",
        enforce_target_unit: false,
        unit_suffix: "N",
        completed: false,
        hint_level_used: 0,
        max_hints: 3,
        action_zh: "沿斜面正交分解重力",
        why_zh: "支持力与斜面垂直，不贡献沿斜面分力",
        worked_answer: "mg sin 30° = 10 N",
      },
      {
        step_id: "step_2",
        step_index: 1,
        kc_id: PRIMARY_KP_ID,
        prompt_zh: "计算加速度 $a$。",
        prompt_en: "Compute acceleration a.",
        answer_type: "numeric",
        options: [],
        quantity_kind: "default",
        enforce_target_unit: true,
        unit_suffix: "m/s²",
        completed: false,
        hint_level_used: 0,
        max_hints: 3,
        action_zh: "代入 a = F_合 / m",
        why_zh: "牛顿第二定律",
        worked_answer: "5 m/s²",
      },
    ],
    concept_rubric: [{ id: "rub_1", point_zh: "沿斜面受力平衡与正交投影", required: true }],
    completed: false,
    independent_pass: false,
    visualizer_engine: "none",
    visualizer_template_id: "",
    worked_example_available: true,
    remix_available: true,
    recommended_remix_seed: 2,
  };

  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const pathname = url.pathname;
    const method = req.method().toUpperCase();

    if (pathname === "/api/dashboard/learning-index") {
      return route.fulfill(
        jsonOk({
          sources: { books: [], mastery: [], reading: [], watching: [], practice: [] },
          failed: [],
        }),
      );
    }

    if (pathname === "/api/auth/session") {
      return route.fulfill(
        jsonOk({
          authenticated: true,
          user: { id: "user_golden", name: "Golden Learner", email: "golden@example.com" },
        }),
      );
    }

    if (pathname === "/api/settings/learning-profile") {
      return route.fulfill(
        jsonOk({
          account: effectiveProfile,
          workspace: null,
          effective: effectiveProfile,
        }),
      );
    }

    if (pathname === "/api/settings/guidance-policy") {
      return route.fulfill(
        jsonOk({
          policy: {
            chat_default_mode: "guided_flexible",
            practice_default_mode: "guided_flexible",
            strict_lock_enabled: false,
            strict_lock_has_pin: false,
            pin_locked_until: null,
            updated_at: 1700000000,
          },
          active_guardrails: {
            spoiler_firewall_v2: false,
            anti_offloading_v2: true,
            worked_example_button_visible: true,
          },
        }),
      );
    }

    if (pathname === "/api/dashboard/continue-learning") {
      return route.fulfill(
        jsonOk({
          resume: null,
          session: null,
          cognitive_profile: {
            initialized: true,
            band: "foundational",
            sub_band: "senior_high",
          },
        }),
      );
    }

    if (pathname === "/api/stem-atlas/subjects") {
      return route.fulfill(
        jsonOk({
          subjects: [
            {
              subject_id: "hs_physics",
              name_zh: "高中物理",
              name_en: "High School Physics",
              stage: "high_school",
              unit_count: 3,
              kp_count: 18,
            },
          ],
        }),
      );
    }

    if (pathname === "/api/mastery-paths/topics" || pathname === "/api/mastery-paths/topics/index") {
      return route.fulfill(jsonOk({ topics: [topicDetail] }));
    }

    if (pathname === `/api/mastery-paths/topics/${PATH_ID}` && method === "GET") {
      return route.fulfill(jsonOk(topicDetail));
    }

    if (pathname === `/api/mastery-paths/topics/${PATH_ID}/sessions` && method === "GET") {
      return route.fulfill(
        jsonOk({
          path_id: PATH_ID,
          sessions: [
            {
              session_id: SESSION_ID,
              title: "牛顿第二定律精讲",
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
        }),
      );
    }

    if (pathname === `/api/sessions/${SESSION_ID}` && method === "GET") {
      return route.fulfill(
        jsonOk({
          session_id: SESSION_ID,
          id: SESSION_ID,
          messages: [],
        }),
      );
    }

    if (pathname === `/api/mastery-paths/topics/${PATH_ID}/knowledge-map` && method === "GET") {
      return route.fulfill(jsonOk(knowledgeMapPayload));
    }

    if (pathname === `/api/mastery-paths/topics/${PATH_ID}/weekly-plan` && method === "GET") {
      return route.fulfill(jsonOk(weeklyPlanV2));
    }

    if (pathname === `/api/mastery-paths/topics/${PATH_ID}/pacing/recompute` && method === "POST") {
      return route.fulfill(jsonOk(weeklyPlanV2));
    }

    if (pathname.endsWith("/toggle") && pathname.includes("/daily-tasks/")) {
      return route.fulfill(
        jsonOk({
          path_id: PATH_ID,
          task_id: "task_mon_1",
          iso_date: "2026-12-07",
          completed: true,
          mutates_fsrs: false,
          mutates_verified_mastered: false,
        }),
      );
    }

    if (
      pathname ===
        `/api/mastery-paths/topics/${PATH_ID}/whiteboard-frames/${PRIMARY_KP_ID}` &&
      method === "GET"
    ) {
      return route.fulfill(jsonOk(whiteboardDeck));
    }

    if (pathname === `/api/mastery-paths/topics/${PATH_ID}/quick-check/grade` && method === "POST") {
      return route.fulfill(
        jsonOk({
          check_id: "qc_incline_1",
          kp_id: PRIMARY_KP_ID,
          verdict: "correct",
          tier_hit: "tier1_sympy",
          latency_ms: 8,
          feedback_zh: "精准！a = g sin 30° = 5 m/s²。",
          familiar_progress: 0.72,
          mutates_verified_mastered: false,
          mutates_fsrs: false,
        }),
      );
    }

    if (pathname === "/api/reading/outcomes") {
      if (method === "POST") {
        const body = JSON.parse(req.postData() || "{}");
        const created = {
          id: `note_${pinnedHighlights.length + 1}`,
          kind: "note" as const,
          title: body.title || "牛顿第二定律公式结构卡",
          prompt: body.prompt || "",
          body: body.body || "$\\vec{F}_{\\text{合}} = m\\vec{a}$",
          revision: 1,
          updated_at: Math.floor(Date.now() / 1000),
          source_count: 1,
          metadata: body.metadata || { path_id: PATH_ID, kp_id: PRIMARY_KP_ID },
        };
        pinnedHighlights.unshift(created);
        return route.fulfill(jsonOk(created));
      }
      return route.fulfill(jsonOk(pinnedHighlights));
    }

    if (pathname === "/api/memory/core-card" && method === "GET") {
      return route.fulfill(
        jsonOk({
          schema_version: 1,
          language: "zh",
          subject_id: "hs_physics",
          path_id: PATH_ID,
          weak_spots: ["斜面正交分解角度判断"],
          recent_breakthrough: "完成矢量合成基础",
          pace_preference: "45 分钟/天",
          rendered_text: "薄弱点：斜面正交分解角度判断 · 当前节奏：45 分钟/天",
          char_count: 26,
          token_estimate: 14,
          user_overridden: false,
          updated_at: new Date().toISOString(),
        }),
      );
    }

    if (pathname === `/api/mastery-paths/topics/${PATH_ID}/step-scaffold/start` && method === "POST") {
      return route.fulfill(jsonOk(stepScaffoldSession));
    }

    if (pathname.endsWith("/reveal-worked-example") && method === "POST") {
      return route.fulfill(
        jsonOk({
          session_id: stepScaffoldSession.session_id,
          kp_id: PRIMARY_KP_ID,
          problem_id: stepScaffoldSession.problem_id,
          worked_example_steps: [
            {
              step_index: 0,
              title_zh: "步骤 1：正交分解重力",
              derivation_markdown: "$F_{\\text{合}} = mg\\sin 30^\\circ = 10\\text{ N}$",
              formula_latex: "F_{\\text{合}} = mg\\sin 30^\\circ",
              pitfall_note_zh: "垂直斜面方向受力平衡。",
            },
            {
              step_index: 1,
              title_zh: "步骤 2：求加速度",
              derivation_markdown: "$a = \\frac{F_{\\text{合}}}{m} = 5\\text{ m/s}^2$",
              formula_latex: "a = \\frac{F_{\\text{合}}}{m}",
              pitfall_note_zh: "方向沿斜面向下。",
            },
          ],
          final_answer_markdown: "$5\\text{ m/s}^2$",
          worked_example_view_count: 1,
          independent_pass: false,
          mutates_verified_mastered: false,
          mutates_fsrs: false,
          remix_available: true,
          recommended_remix_seed: 2,
        }),
      );
    }

    if (pathname === "/api/question-notebook/practice/exam-cheatsheet" && method === "POST") {
      return route.fulfill(
        jsonOk({
          title: "高中物理 · 牛顿定律 A4 考前速查表",
          markdown: [
            "# 高中物理 · 牛顿定律 A4 考前速查表",
            "",
            "## 核心公式",
            "- $\\vec{F}_{\\text{合}} = m\\vec{a}$",
            "",
            "## 已收录课堂重点",
            `- 课堂重点数量：${pinnedHighlights.length}`,
          ].join("\n"),
          item_count: Math.max(1, pinnedHighlights.length),
          generated_at: new Date().toISOString(),
          pinned_notes_count: pinnedHighlights.length,
          pinned_notes: pinnedHighlights.map((item) => ({
            id: item.id,
            title: item.title,
            body: item.body,
          })),
        }),
      );
    }

    if (pathname.startsWith("/api/review")) {
      return route.fulfill(
        jsonOk({
          due_count: 1,
          overdue_count: 0,
          reviewed_today: 0,
          summary: { due_count: 1 },
        }),
      );
    }

    if (pathname === "/api/settings/beta-telemetry/event" && method === "POST") {
      return route.fulfill(jsonOk({ ok: true }));
    }

    if (pathname.startsWith("/api/question-notebook/practice/session-guards/")) {
      return route.fulfill(jsonOk({ strict_lock: false, worked_example_available: true }));
    }

    if (pathname === `/api/mastery-paths/progress/${PATH_ID}/events`) {
      return route.fulfill(jsonOk({ events: [], revision: 1 }));
    }

    if (pathname === `/api/mastery-paths/topics/${PATH_ID}/ask-hint`) {
      return route.fulfill(jsonOk({ hint: "" }));
    }

    if (pathname === `/api/mastery-paths/offline-pack/${PRIMARY_KP_ID}`) {
      return route.fulfill(
        jsonOk({
          kc_id: PRIMARY_KP_ID,
          subject_id: "hs_physics",
          feynman_card: null,
          step_branches: {},
          misconception_branches: {},
          has_prebaked_tree: false,
        }),
      );
    }

    if (pathname === "/api/mastery-paths/review-strategies") {
      return route.fulfill(jsonOk({ strategies: [] }));
    }

    if (pathname.endsWith("/history") && method === "GET") {
      return route.fulfill(
        jsonOk({
          items: [],
          session_runs: [],
          next_cursor: null,
          has_more: false,
          unavailable_workspaces: [],
        }),
      );
    }

    return route.fallback();
  });
}

test.describe("First 5-Minute Golden Path (Blueprint §五 T+00:00 -> T+05:00)", () => {
  test("warm chat hero -> course hub -> whiteboard lecture + quick check -> zen practice worked example -> prerequisite tree + schedule + cheatsheet", async ({
    page,
    context,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });

    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") {
        const text = msg.text();
        if (
          !/Failed to load resource: the server responded with a status of (404|405)/.test(text) &&
          !/WebSocket connection to .*\/ws\//.test(text)
        ) {
          consoleErrors.push(text);
        }
      }
    });
    page.on("pageerror", (err) => {
      pageErrors.push(err.message);
    });

    await mockUiRuntime(context, { language: "zh", theme: "light" });
    await context.routeWebSocket(/\/ws(?:\/|\?|$)/, (ws) => {
      ws.onMessage(() => {});
    });

    await installGoldenPathMocks(page);

    // T+00:00 — Minimal /chat home (HomeWarmHero hidden by default)
    await page.goto("/chat", { waitUntil: "domcontentloaded" });
    await expect(page.locator("#learning-start-title")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId("home-warm-hero")).toHaveCount(0);
    await assertNoHorizontalOverflow(page, "T+00:00 /chat");
    await assertZeroInternalLeaks(page, "T+00:00 /chat");

    // T+00:45 — Course Hub
    await page.goto("/learning/mastery", { waitUntil: "domcontentloaded" });
    await expect(page.locator("main").first()).toBeVisible({ timeout: 15_000 });
    await assertNoHorizontalOverflow(page, "T+00:45 /learning/mastery");
    await assertZeroInternalLeaks(page, "T+00:45 /learning/mastery");

    // T+01:30 — Whiteboard Lecture (FormulaAnatomyCard + Pin Keypoint + Quick Check)
    await page.goto(
      `/learning/mastery/${PATH_ID}/sessions/${SESSION_ID}?kc=${PRIMARY_KP_ID}&stage=learn`,
      { waitUntil: "domcontentloaded" },
    );
    await expect(page.getByTestId("whiteboard-lecture-stage")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId("wb-chart-formula_anatomy_card")).toBeVisible({ timeout: 10_000 });
    await assertCleanKatexDom(page, "T+01:30 whiteboard frame 1");

    await page.getByTestId("wb-pin-frame-btn").click();
    await expect(page.getByTestId("wb-pinned-toast")).toBeVisible({ timeout: 5_000 });

    await page.getByTestId("wb-tutor-drawer-toggle").click();
    await expect(page.getByTestId("wb-tutor-drawer")).toBeVisible({ timeout: 5_000 });
    await page.getByTestId("wb-rail-tab-highlights").click();
    await expect(page.getByTestId("wb-highlight-item-0")).toBeVisible({ timeout: 5_000 });
    await page.getByTestId("wb-tutor-drawer-close").click();
    await expect(page.getByTestId("wb-tutor-drawer")).toHaveCount(0);

    await page.getByTestId("wb-next-frame-btn").click();
    await expect(page.getByTestId("wb-quick-check-card")).toBeVisible({ timeout: 8_000 });
    await page.getByTestId("wb-quick-check-input").fill("5");
    await page.getByTestId("wb-quick-check-submit-btn").click();
    await expect(page.getByTestId("wb-quick-check-feedback")).toBeVisible({ timeout: 8_000 });
    await assertZeroInternalLeaks(page, "T+01:30 whiteboard quick check");

    // T+03:00 — Zen Practice + Worked Example
    await page.getByTestId("wb-enter-practice-cta").click();
    await expect(page.getByTestId("step-scaffold-card")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId("step-reveal-worked-example-btn")).toBeVisible({ timeout: 8_000 });
    await page.getByTestId("step-reveal-worked-example-btn").click();
    await expect(page.getByTestId("step-worked-example-panel")).toBeVisible({ timeout: 8_000 });
    await assertCleanKatexDom(page, "T+03:00 worked example");
    await assertZeroInternalLeaks(page, "T+03:00 practice");

    // T+04:15 — KnowledgeMap (3-Col Prerequisite Tree + Star Map) + 4-in-1 Schedule + A4 Cheatsheet
    await page.goto(`/learning/mastery/${PATH_ID}`, {
      waitUntil: "domcontentloaded",
    });
    await expect(page.getByTestId("three-col-prereq-tree")).toBeVisible({ timeout: 15_000 });
    await page.getByTestId("tree-locate-current-btn").click();
    await page.getByTestId("knowledge-map-view-starmap").click();
    await expect(page.getByTestId("mastery-star-map")).toBeVisible({ timeout: 8_000 });
    await assertNoHorizontalOverflow(page, "T+04:15 MasteryStarMap");

    await page.getByTestId("path-tab-schedule").click();
    await expect(page.getByTestId("learning-center-schedule-panel")).toBeVisible({ timeout: 10_000 });

    await page.getByTestId("path-open-cheatsheet-btn").click();
    await expect(page.getByTestId("exam-cheatsheet-modal")).toBeVisible({ timeout: 8_000 });
    await expect(page.getByTestId("exam-cheatsheet-content")).toBeVisible({ timeout: 8_000 });
    await assertCleanKatexDom(page, "T+04:45 cheatsheet");
    await assertZeroInternalLeaks(page, "T+04:45 cheatsheet");

    expect(pageErrors, "Uncaught page errors").toEqual([]);
    expect(consoleErrors, "Console errors").toEqual([]);
  });
});
