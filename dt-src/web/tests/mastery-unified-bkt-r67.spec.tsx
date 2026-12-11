import { render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { ModuleOutline } from "@/components/space/learning/ModuleOutline";
import { LearningBoard } from "@/components/space/learning/LearningBoard";
import { ensureLanguage, initI18n } from "@/i18n/init";
import type { BoardModule, MasteryTopic } from "@/lib/learning-api";

initI18n("zh");

beforeEach(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
});

it("renders unified BKT pending-confirmation and decaying badges in ModuleOutline without relocking Lesson 2", async () => {
  await ensureLanguage("zh");
  await initI18n().changeLanguage("zh");
  const topic: MasteryTopic = {
    path_id: "calc_path_r67",
    name: "微积分通关路径",
    metadata: {
      path_id: "calc_path_r67",
      goal: "微积分核心定理",
      description: "",
      emoji: "📐",
      map_seed: 1,
      status: "active",
      created_at: 100,
      updated_at: 200,
    },
    sources: [],
    path_revision: 3,
    next: {
      action: "explain",
      knowledge_point_id: "kp_3",
      knowledge_point_name: "隐函数求导法则",
      knowledge_point_type: "procedure",
      status: "new",
      gate: "quantitative",
      mastery: 0,
      threshold: 0.9,
      reason: "",
      forgetting_risk: 0,
      pending_prompt: "",
      session_id: "",
    },
    map: {
      name: "微积分通关路径",
      counts: { mastered: 2, learning: 0, new: 1, total: 3 },
      due_reviews: 2,
      complete: false,
      modules: [
        {
          id: "m1",
          name: "导数与链式法则",
          objective: "独立运用链式与隐函数求导",
          order: 0,
          mastered: 2,
          total: 3,
          knowledge_points: [
            {
              id: "kp_1",
              name: "极限与连续性",
              type: "concept",
              prerequisite_ids: [],
              topic_source_ids: [],
              status: "mastered",
              mastery: 1,
              live_mastery: 0.54,
              acquisition_score: 0.81,
              retention_state: "decaying",
              mastery_source: "system",
              override_note: "",
            },
            {
              id: "kp_2",
              name: "链式法则几何直觉",
              type: "concept",
              prerequisite_ids: ["kp_1"],
              topic_source_ids: [],
              status: "mastered",
              mastery: 1,
              live_mastery: 0.72,
              retention_state: "pending_confirmation",
              mastery_source: "system",
              override_note: "",
            },
            {
              id: "kp_3",
              name: "隐函数求导法则",
              type: "procedure",
              prerequisite_ids: ["kp_2"],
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
    reviews: [],
    learner_profile: null,
    session_count: 1,
    updated_at: 200,
  };

  render(
    <ModuleOutline
      topic={topic}
      revision={3}
      selectedId={null}
      zh={true}
      onSelect={() => {}}
      onOverride={async () => {}}
    />,
  );

  expect(screen.getByTestId("kp-decaying-badge").textContent).toContain("54%");
  expect(screen.getByText("习得就绪度 81%")).toBeVisible();
  expect(screen.getByText("实时保持度 54%")).toBeVisible();
  expect(
    screen.getByTestId("kp-pending-confirmation-badge").textContent,
  ).toContain("72%");
  // Downstream kp_3 remains the active Next step!
  expect(screen.getByText("隐函数求导法则")).toBeTruthy();
});

it("renders unified retention badges on LearningBoard cards", () => {
  const modules: BoardModule[] = [
    {
      id: "m1",
      name: "导数与链式法则",
      order: 0,
      mastered: 2,
      total: 2,
      cards: [
        {
          id: "kp_1",
          name: "极限与连续性",
          type: "concept",
          module_id: "m1",
          module_name: "导数与链式法则",
          status: "mastered",
          mastery_level: 0.54,
          live_mastery: 0.54,
          retention_state: "decaying",
          next_review_at: 1000,
          position: { column: 0, row: 0 },
        },
        {
          id: "kp_2",
          name: "链式法则几何直觉",
          type: "concept",
          module_id: "m1",
          module_name: "导数与链式法则",
          status: "mastered",
          mastery_level: 0.72,
          live_mastery: 0.72,
          retention_state: "pending_confirmation",
          next_review_at: 2000,
          position: { column: 0, row: 1 },
        },
      ],
    },
  ];

  render(
    <LearningBoard
      pathId="calc_path_r67"
      modules={modules}
      revision={3}
      zh={true}
      onStartTutoring={() => {}}
    />,
  );

  expect(screen.getByTestId("board-kp-decaying-badge")).toBeTruthy();
  expect(screen.getByTestId("board-kp-pending-badge")).toBeTruthy();
});
