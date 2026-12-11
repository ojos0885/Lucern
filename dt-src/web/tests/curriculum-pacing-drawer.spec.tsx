import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import phase1En from "@/locales/en/app.json";
import { CurriculumPacingDrawer } from "@/components/space/learning/CurriculumPacingDrawer";
import type {
  PacingPreferencesUpdateRequest,
  WeeklyPacingPlanResponse,
} from "@/lib/learning-api";

beforeAll(() => {
  const i18n = initI18n("en");
  i18n.addResourceBundle("en", "app", phase1En, true, true);
});

afterEach(() => {
  cleanup();
});

function makePlan(
  overrides: Partial<WeeklyPacingPlanResponse> = {},
): WeeklyPacingPlanResponse {
  return {
    path_id: "path_j_chem",
    subject_id: "j_chem",
    week_start: "2026-12-01",
    study_goal: "sync_class",
    weekly_minutes_budget: 180,
    study_days_per_week: 5,
    daily_budget_minutes: 36,
    target_exam_date: null,
    current_school_unit_id: "u05",
    active_unfolded_tiers: ["A", "B"],
    overdue_cap_applied: true,
    deferred_overdue_count: 14,
    deferred_c_tier_kcs: ["j_chem.u07.t01.s01"],
    burnout_rescheduled: true,
    burnout_notice_zh: "已为你自动顺延次要拔高内容，并将待复习题目平滑分散到本周各天。",
    burnout_notice_en:
      "Extension topics have been deferred smoothly and pending reviews spread evenly across this week.",
    days: [
      {
        day_index: 1,
        budget_minutes: 36,
        buckets: { new_min: 14, interleave_min: 12, delayed_min: 10 },
        m0_patch_kcs: [],
        new_lesson_kcs: ["j_chem.u05.t01.s01"],
        interleave_review_kcs: ["j_chem.u02.t01.s01"],
        delayed_recall_kcs: ["j_chem.u01.t01.s01"],
        unit_checkpoint_id: null,
      },
      {
        day_index: 2,
        budget_minutes: 36,
        buckets: { new_min: 16, interleave_min: 12, delayed_min: 8 },
        m0_patch_kcs: [],
        new_lesson_kcs: ["j_chem.u05.t02.s01"],
        interleave_review_kcs: [],
        delayed_recall_kcs: [],
        unit_checkpoint_id: null,
      },
    ],
    ...overrides,
  };
}

describe("CurriculumPacingDrawer", () => {
  it("switches 4 study goals, toggles Tier-C while keeping min_length >= 1, renders 3-bucket schedule and warm anti-burnout banner with zero 99+ badges", async () => {
    const onUpdatePreferences = vi.fn(
      async (req: PacingPreferencesUpdateRequest): Promise<WeeklyPacingPlanResponse> => ({
        ...makePlan(),
        ...(req.study_goal ? { study_goal: req.study_goal } : {}),
        ...(req.active_unfolded_tiers
          ? { active_unfolded_tiers: req.active_unfolded_tiers }
          : {}),
      }),
    );

    const onSelectKc = vi.fn();
    const { container } = render(
      <CurriculumPacingDrawer
        open
        onClose={vi.fn()}
        pathId="path_j_chem"
        plan={makePlan()}
        onUpdatePreferences={onUpdatePreferences}
        onSelectKc={onSelectKc}
        kcLabelMap={{
          "j_chem.u05.t01.s01": "Law of Conservation of Mass",
          "j_chem.u02.t01.s01": "Properties of Oxygen",
          "j_chem.u01.t01.s01": "Physical vs Chemical Change",
        }}
      />,
    );

    // Warm anti-burnout banner & zero 99+ red overdue badge
    const banner = screen.getByTestId("pacing-anti-burnout-banner");
    expect(banner).toHaveTextContent("Extension topics have been deferred smoothly");
    expect(banner).toHaveTextContent("14 queued review items");
    expect(container.textContent ?? "").not.toContain("99+");
    // Zero raw internal KC IDs leaked in UI text
    expect(container.textContent ?? "").not.toMatch(/j_chem\.u\d+/);
    expect(screen.getByTestId("pacing-day-1")).toHaveTextContent(
      "Law of Conservation of Mass",
    );
    expect(screen.getByTestId("pacing-day-2")).toHaveTextContent(
      "Study Task 1",
    );
    const kcBtn = screen.getByTestId("pacing-kc-btn-1-0");
    expect(kcBtn.className).toContain("min-h-[44px]");
    fireEvent.click(kcBtn);
    expect(onSelectKc).toHaveBeenCalledWith("j_chem.u05.t01.s01");

    // 4 study goal switcher
    for (const goal of [
      "sync_class",
      "self_study",
      "remediate_gaps",
      "exam_sprint",
    ] as const) {
      expect(screen.getByTestId(`pacing-goal-${goal}`)).toBeInTheDocument();
    }
    fireEvent.click(screen.getByTestId("pacing-goal-exam_sprint"));
    await waitFor(() =>
      expect(onUpdatePreferences).toHaveBeenCalledWith({
        study_goal: "exam_sprint",
      }),
    );
    await waitFor(() =>
      expect(screen.getByTestId("pacing-goal-self_study")).not.toBeDisabled(),
    );

    // Switch to self_study to expose the unified Tier-C extension toggle
    fireEvent.click(screen.getByTestId("pacing-goal-self_study"));
    await waitFor(() =>
      expect(onUpdatePreferences).toHaveBeenCalledWith({
        study_goal: "self_study",
      }),
    );
    expect(screen.queryByTestId("pacing-tier-c-toggle")).not.toBeInTheDocument();

    // Toggle Tier-C ON via unified self-study button
    const toggle = await screen.findByTestId("pacing-self-study-tier-btn");
    await waitFor(() => expect(toggle).not.toBeDisabled());
    expect(toggle).toHaveTextContent("Core essentials only");
    fireEvent.click(toggle);
    await waitFor(() =>
      expect(onUpdatePreferences).toHaveBeenCalledWith({
        active_unfolded_tiers: ["A", "B", "C"],
      }),
    );

    // 3-bucket daily schedule
    const day1 = screen.getByTestId("pacing-day-1");
    expect(day1).toHaveTextContent("New 14m");
    expect(day1).toHaveTextContent("Mixed 12m");
    expect(day1).toHaveTextContent("Recheck 10m");
  });

  it("never sends an empty active_unfolded_tiers array when toggling Tier-C off from ['C']", async () => {
    const onUpdatePreferences = vi.fn(
      async (req: PacingPreferencesUpdateRequest): Promise<WeeklyPacingPlanResponse> => ({
        ...makePlan({ active_unfolded_tiers: req.active_unfolded_tiers ?? ["A"] }),
      }),
    );

    render(
      <CurriculumPacingDrawer
        open
        onClose={vi.fn()}
        pathId="path_j_chem"
        plan={makePlan({ study_goal: "self_study", active_unfolded_tiers: ["C"] })}
        onUpdatePreferences={onUpdatePreferences}
      />,
    );

    expect(screen.queryByTestId("pacing-tier-c-toggle")).not.toBeInTheDocument();
    const toggle = screen.getByTestId("pacing-self-study-tier-btn");
    expect(toggle).toHaveTextContent("Core + extension topics");
    fireEvent.click(toggle);
    await waitFor(() =>
      expect(onUpdatePreferences).toHaveBeenCalledWith({
        active_unfolded_tiers: ["A"],
      }),
    );
  });
});
