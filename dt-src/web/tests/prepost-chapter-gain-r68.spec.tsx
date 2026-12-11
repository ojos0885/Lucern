import type { ComponentProps } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { ModuleOutline } from "@/components/space/learning/ModuleOutline";
import type { ChapterCheckpointResult } from "@/lib/closed-loop-api";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      if (key === "closedLoop.chapterGainBadge" && opts) {
        return `学前 ${opts.pre}% → 学后 ${opts.post}% (${opts.delta}%)`;
      }
      return key;
    },
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/components/space/learning/ObjectiveDrawer", () => ({
  ObjectiveDrawer: () => null,
}));

vi.mock("@/components/space/learning/ChapterBossCheckpointModal", () => ({
  ChapterBossCheckpointModal: ({ onSubmitted }: { onSubmitted: (result: ChapterCheckpointResult) => void }) => (
    <button type="button" onClick={() => onSubmitted({
      mode: "boss", score_pct: 10, pretest_score_pct: 33, best_score_pct: 100, gain_delta_pct: 40,
    } as ChapterCheckpointResult)}>Submit mock checkpoint</button>
  ),
}));

describe("Round 68 P1: Optional Pre-Test trigger & Pre/Post Chapter Gain Badge", () => {
  it("renders pre-test button on unbaselined modules and gain delta pill when pre+post exist", () => {
    const topic = {
      path_id: "calc_gain_r68",
      name: "微积分增益闭环路径",
      progress: { mastered: 2, total: 3, percent: 67, completed: false },
      next: {
        knowledge_point_id: "kp_3",
        knowledge_point_name: "分部积分法",
        module_id: "mod_2",
        module_name: "第二章 分部积分",
        action: "learn",
        reason: "next",
      },
      map: {
        modules: [
          {
            id: "mod_1",
            name: "第一章 导数与定积分",
            objective: "独立完成链式法则与换元定积分",
            mastered: 2,
            total: 2,
            boss_checkpoint_passed: true,
            boss_best_score_pct: 100,
            pretest_score_pct: 33,
            gain_delta_pct: 67,
            knowledge_points: [
              { id: "kp_1", name: "复合函数链式求导", status: "mastered", mastery: 1, attempts: 2, type: "procedure", is_next: false },
            ],
          },
          {
            id: "mod_2",
            name: "第二章 分部积分",
            objective: "掌握分部积分公式选择技巧",
            mastered: 0,
            total: 1,
            knowledge_points: [
              { id: "kp_3", name: "分部积分法", status: "new", mastery: 0, attempts: 0, type: "procedure", is_next: true },
            ],
          },
        ],
      },
      sessions: [],
      review: { due_count: 0, due_items: [], target_retention: 0.9, policy: "default", total_scheduled: 0 },
    } as unknown as ComponentProps<typeof ModuleOutline>["topic"];

    render(
      <ModuleOutline
        topic={topic}
        selectedId={null}
        revision={0}
        zh
        onSelect={vi.fn()}
        onOverride={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    const gainBadge = screen.getByTestId("chapter-gain-delta-badge");
    expect(gainBadge.textContent).toContain("学前 33% → 学后 100% (+67%)");
    expect(screen.getByTestId("chapter-pretest-trigger-btn")).toBeTruthy();

    fireEvent.click(screen.getAllByTestId("chapter-boss-trigger-btn")[0]);
    const submitMockBtn = screen.getByText("Submit mock checkpoint");
    expect(submitMockBtn.closest("header")).toBeNull();
    fireEvent.click(submitMockBtn);
    expect(gainBadge.textContent).toContain("学前 33% → 学后 73% (+40%)");
  });
});
