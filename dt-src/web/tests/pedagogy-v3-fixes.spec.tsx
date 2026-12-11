import React from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import enApp from "@/locales/en/app.json";
import zhApp from "@/locales/zh/app.json";
import { ThreeColPrerequisiteTree } from "@/features/pedagogy/components/ThreeColPrerequisiteTree";
import { MasteryStarMap } from "@/features/pedagogy/components/MasteryStarMap";
import { LearningCenterSchedulePanel } from "@/features/pedagogy/components/LearningCenterSchedulePanel";
import type {
  KnowledgeMapResponse,
  WeeklyPacingPlanV2Response,
} from "@/features/pedagogy/transport/knowledge-map-api";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/learning/mastery/path_j_phys",
  useSearchParams: () => new URLSearchParams(),
}));

beforeAll(() => {
  const i18n = initI18n("zh");
  i18n.addResourceBundle("en", "app", enApp, true, true);
  i18n.addResourceBundle("zh", "app", zhApp, true, true);
});

afterEach(() => {
  cleanup();
});

const SAMPLE_MAP: KnowledgeMapResponse = {
  path_id: "path_j_phys",
  source_kind: "stem_atlas_v2",
  subject_id: "j_phys",
  title_zh: "初中物理",
  overall_mastery_pct: 12,
  state_summary: { verified: 1, learning: 1, review_due: 0, unseen: 2 },
  current_focus: {
    unit_id: "u03",
    topic_id: "u03.t01",
    sub_kc_id: "j_phys.u03.t01.s1",
    reason_zh: "先修热学温度测量",
  },
  units: [
    {
      unit_id: "u01",
      order: 1,
      layer: 0,
      column_hint: 0,
      name_zh: "机械运动与基本测量",
      core_literacy_goals_zh: ["掌握刻度尺读数"],
      mandatory_experiments: [],
      prereq_units: [],
      successor_units: ["u03"],
      segment_counts: { verified: 1, learning: 0, review_due: 0, unseen: 0 },
      topics: [
        {
          topic_id: "u01.t01",
          unit_id: "u01",
          title_zh: "长度与时间测量",
          textbook_section: "1.1",
          est_minutes: 15,
          prereq_topic_ids: [],
          prereq_badge: "completed",
          sub_kcs: [
            {
              sub_kc_id: "j_phys.u01.t01.s1",
              name_zh: "刻度尺估读",
              kp_type: "procedure",
              tier: "A",
              est_minutes: 10,
              raw_state: "verified",
              ui_state: "verified",
              familiar_progress: 1,
              prerequisite_ids: [],
              priority_consolidate: false,
              fire_implicitly_refreshed: false,
              whiteboard_ready: true,
              cross_subject_bridges: [],
            },
          ],
        },
      ],
    },
    {
      unit_id: "u03",
      order: 3,
      layer: 1,
      column_hint: 0,
      name_zh: "物态变化与温度计 $0^\\circ\\text{C}$",
      core_literacy_goals_zh: ["理解摄氏温标定标"],
      mandatory_experiments: ["**M3 用常见温度计测量温度** (u03.t01)"],
      prereq_units: ["u01"],
      successor_units: [],
      segment_counts: { verified: 0, learning: 1, review_due: 0, unseen: 2 },
      topics: [
        {
          topic_id: "u03.t01",
          unit_id: "u03",
          title_zh: "温度与温度计",
          textbook_section: "3.1",
          est_minutes: 20,
          prereq_topic_ids: [],
          prereq_badge: "current_focus",
          sub_kcs: [
            {
              sub_kc_id: "j_phys.u03.t01.s1",
              name_zh: "冰水混合物 $0^\\circ\\text{C}$",
              kp_type: "concept",
              tier: "A",
              est_minutes: 12,
              raw_state: "practicing",
              ui_state: "learning",
              familiar_progress: 0.4,
              prerequisite_ids: [],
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
    { from_unit_id: "u01", to_unit_id: "u03", edge_kind: "hard_prereq" },
  ],
  cross_subject_bridges: [
    {
      bridge_id: "b1",
      source_kc_id: "j_phys.u03.t01.s1",
      target_subject_id: "j_math",
      target_subject_name_zh: "初中数学",
      target_kc_id: "j_math.u01.t01.s1",
      target_kc_name_zh: "正负数与数轴",
      relation_zh: "温度计刻度对应数轴",
    },
  ],
};

const SAMPLE_PLAN: WeeklyPacingPlanV2Response = {
  path_id: "path_j_phys",
  subject_id: "j_phys",
  week_start: "2026-12-01",
  today_iso: "2026-12-05",
  study_goal: "sync_class",
  weekly_minutes_budget: 180,
  study_days_per_week: 5,
  daily_budget_minutes: 36,
  active_unfolded_tiers: ["A"],
  overdue_cap_applied: false,
  deferred_overdue_count: 0,
  burnout_rescheduled: false,
  burnout_notice_zh: "",
  gantt_stages: [
    {
      stage_id: "st1",
      label_zh: "第一阶段：机械运动",
      start_date: "2026-12-01",
      end_date: "2026-12-07",
      progress_pct: 75,
      status: "active",
    },
    {
      stage_id: "st2",
      label_zh: "第二阶段：物态变化",
      start_date: "2026-12-08",
      end_date: "2026-12-14",
      progress_pct: 10,
      status: "upcoming",
    },
  ],
  days: [
    {
      day_index: 0,
      iso_date: "2026-12-05",
      weekday_slot: "mon",
      is_today: true,
      budget_minutes: 36,
      buckets: {},
      m0_patch_kcs: [],
      new_lesson_kcs: ["j_phys.u03.t01.s1"],
      interleave_review_kcs: [],
      delayed_recall_kcs: [],
      why_scheduled_zh: "巩固温度计读数",
      why_scheduled_en: "Practice thermometer reading",
      tasks: [
        {
          task_id: "t1",
          kp_id: "j_phys.u03.t01.s1",
          title_zh: "理解标准大气压下沸点 $100^\\circ\\text{C}$ 与冰点 $0^\\circ\\text{C}$ 的定义",
          bucket: "new_lesson",
          tag_zh: "核心概念",
          est_minutes: 15,
          quadrant: "core_new",
          recommended_action: "learn_whiteboard",
          action_href: "/learning/mastery/path_j_phys/sessions/new",
          completed: false,
        },
      ],
    },
  ],
};

describe("Track 2 v3.0 Pedagogy Map & Schedule Fixes", () => {
  it("ThreeColPrerequisiteTree removes [- 100% +] zoom controls while preserving core controls", () => {
    render(
      <ThreeColPrerequisiteTree
        data={SAMPLE_MAP}
        pathId="path_j_phys"
        onViewChange={vi.fn()}
      />,
    );

    expect(screen.getByTestId("three-col-prereq-tree")).toBeInTheDocument();
    expect(screen.getByTestId("tree-locate-current-btn")).toBeInTheDocument();
    expect(screen.getByTestId("knowledge-map-view-tree")).toBeInTheDocument();
    expect(screen.getByTestId("knowledge-map-view-starmap")).toBeInTheDocument();

    expect(screen.queryByTestId("tree-zoom-out-btn")).toBeNull();
    expect(screen.queryByTestId("tree-zoom-reset-btn")).toBeNull();
    expect(screen.queryByTestId("tree-zoom-in-btn")).toBeNull();
  });

  it("MasteryStarMap renders 196x68 unit cards, top cross-subject ribbon, zoom toolbar, and strips trailing IDs from experiments", () => {
    render(<MasteryStarMap data={SAMPLE_MAP} onViewChange={vi.fn()} />);

    const u03Group = screen.getByTestId("starmap-unit-u03");
    const rect = u03Group.querySelector("rect");
    expect(rect).toHaveAttribute("width", "196");
    expect(rect).toHaveAttribute("height", "68");
    expect(u03Group.querySelector("foreignObject")).not.toBeNull();
    expect(u03Group.textContent).toContain("物态变化与温度计");

    // Top cross-subject ribbon replaces bottom cross-screen spaghetti
    const ribbon = screen.getByTestId("starmap-cross-subject-ribbon");
    expect(ribbon).toHaveTextContent("初中数学");
    expect(ribbon).toHaveTextContent("正负数与数轴");

    // Explicit zoom toolbar works
    const resetBtn = screen.getByTestId("starmap-zoom-reset-btn");
    expect(resetBtn).toHaveTextContent("100%");
    fireEvent.click(screen.getByTestId("starmap-zoom-in-btn"));
    expect(resetBtn).toHaveTextContent("115%");
    fireEvent.click(resetBtn);
    expect(resetBtn).toHaveTextContent("100%");

    // Mandatory experiments strip trailing internal ID `(u03.t01)`
    const drawer = screen.getByTestId("starmap-goal-drawer");
    expect(drawer).toHaveTextContent("M3 用常见温度计测量温度");
    expect(drawer.textContent).not.toContain("(u03.t01)");
  });

  it("LearningCenterSchedulePanel renders horizontal Gantt with isolated today line and line-clamp-2 weekly task titles", () => {
    render(
      <LearningCenterSchedulePanel
        pathId="path_j_phys"
        initialPlan={SAMPLE_PLAN}
      />,
    );

    const gantt = screen.getByTestId("schedule-gantt-view");
    expect(gantt).toBeInTheDocument();
    expect(screen.getByTestId("schedule-gantt-today-line")).toBeInTheDocument();
    expect(gantt).toHaveTextContent("第一阶段：机械运动");
    expect(gantt).toHaveTextContent("第二阶段：物态变化");

    const pill = screen.getByTestId("schedule-pill-t1");
    expect(pill.innerHTML).toContain("line-clamp-2");
    expect(pill.querySelector(".katex")).not.toBeNull();
  });
});
