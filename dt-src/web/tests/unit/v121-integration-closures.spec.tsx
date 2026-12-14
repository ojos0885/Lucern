import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import { usePracticeHotkeys } from "@/components/learning/practice/session/usePracticeHotkeys";
import { StepBranchDrawer } from "@/components/learning/StepBranchDrawer";
import { IntuitionHookMicroCard } from "@/components/learning/IntuitionHookMicroCard";
import { SAMPLE_PACK_HOOK_PRESETS } from "@/lib/p1-hook-presets";
import { StepScaffoldCard } from "@/components/space/learning/StepScaffoldCard";
import { isTopLayerOverlayActive } from "@/lib/practice-keyboard";
import type { StepScaffoldSessionResponse, StepSubmitResponse } from "@/lib/learning-api";

vi.mock("@/features/pedagogy/transport/guidance-policy-api", () => ({
  getGuidancePolicy: vi.fn(async () => ({
    strict_lock_enabled: false,
    has_pin: false,
    default_mode: "balanced",
  })),
  revealWorkedExample: vi.fn(),
  GuidancePolicyApiError: class extends Error {},
}));

vi.mock("@/lib/learning-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/learning-api")>();
  return {
    ...actual,
    fetchOfflineKcPack: vi.fn(async () => null),
  };
});

beforeAll(async () => {
  await initI18n("zh");
});

afterEach(() => {
  cleanup();
});

function PracticeHotkeyHarness({
  onSetAnswer,
  onReveal,
  onRate,
}: {
  onSetAnswer: (val: string) => void;
  onReveal: () => void;
  onRate: (rating: string) => void;
}) {
  usePracticeHotkeys({
    activeRemediation: "none",
    answer: "A",
    appealOpen: false,
    busy: false,
    choices: [
      ["A", "Option A"],
      ["B", "Option B"],
    ],
    choicesHidden: false,
    confidence: null,
    conflict: false,
    correct: null,
    draft: { controller: null } as never,
    examMode: false,
    handwrittenImg: null,
    multi: false,
    pocketOpen: false,
    question: { id: 1 } as never,
    rate: (async (r: string) => onRate(r)) as never,
    reveal: (async () => onReveal()) as never,
    revealed: false,
    setActiveRemediation: vi.fn(),
    setAnswer: onSetAnswer as never,
    setAppealOpen: vi.fn(),
    setConfidence: vi.fn(),
    setPocketOpen: vi.fn(),
    submission: { current: null },
    submitExamTurn: vi.fn(async () => {}),
    transferVerdict: null,
  });
  return <div data-testid="practice-surface">Practice Active</div>;
}

describe("v1.2.1 Cross-Branch Frontend Integration Closures", () => {
  it("blocks background practice hotkeys (1-4, A-D, Enter, Esc) while StepBranchDrawer is open", () => {
    const onSetAnswer = vi.fn();
    const onReveal = vi.fn();
    const onRate = vi.fn();
    const onCloseDrawer = vi.fn();

    render(
      <>
        <PracticeHotkeyHarness
          onSetAnswer={onSetAnswer}
          onReveal={onReveal}
          onRate={onRate}
        />
        <StepBranchDrawer
          open
          onClose={onCloseDrawer}
          sourceText={"1. 设 $P(A) > 0$\n2. 则 $P(B|A) = P(AB)/P(A)$"}
          language="zh"
        />
      </>,
    );

    expect(screen.getByTestId("step-branch-drawer")).toBeTruthy();
    expect(isTopLayerOverlayActive(document.body)).toBe(true);

    fireEvent.keyDown(window, { key: "2" });
    fireEvent.keyDown(window, { key: "B" });
    fireEvent.keyDown(window, { key: "Enter" });

    expect(onSetAnswer).not.toHaveBeenCalled();
    expect(onReveal).not.toHaveBeenCalled();
    expect(onRate).not.toHaveBeenCalled();

    // Esc closes the drawer without triggering practice shortcuts
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onCloseDrawer).toHaveBeenCalledTimes(1);
  });

  it("ignores Windows Chromium IME keyCode 229 and key Process across practice & intuition hotkeys", () => {
    const onSetAnswer = vi.fn();
    const onReveal = vi.fn();
    const onRate = vi.fn();
    const onIntuitionAnswer = vi.fn();

    render(
      <>
        <PracticeHotkeyHarness
          onSetAnswer={onSetAnswer}
          onReveal={onReveal}
          onRate={onRate}
        />
        <IntuitionHookMicroCard
          enableHotkeys
          onAnswered={onIntuitionAnswer}
          preset={SAMPLE_PACK_HOOK_PRESETS.humanities_reading}
        />
      </>,
    );

    // Windows Chromium IME composition emits keyCode=229 even when isComposing is false
    fireEvent.keyDown(window, { key: "1", keyCode: 229, isComposing: false });
    fireEvent.keyDown(window, { key: "Enter", keyCode: 229, isComposing: false });
    fireEvent.keyDown(window, { key: "Process", isComposing: false });

    expect(onSetAnswer).not.toHaveBeenCalled();
    expect(onReveal).not.toHaveBeenCalled();
    expect(onIntuitionAnswer).not.toHaveBeenCalled();
  });

  it("mounts ExamVariantPreviewCard in StepScaffoldCard upon completion with exam_variants payload", async () => {
    const session: StepScaffoldSessionResponse = {
      session_id: "sess_variant_1",
      path_id: "path_prob",
      atlas_kc_id: "u_prob.u01.c1",
      kc_name_zh: "条件概率",
      subject_id: "u_prob",
      unit_id: "u_prob.u01",
      problem_id: "prob_1",
      mode: "L2",
      phase: "p5_l2_transfer",
      discipline_family: "math",
      stem_zh: "已知 $P(A)=0.5, P(AB)=0.2$，求 $P(B|A)$。",
      stem_en: "Given $P(A)=0.5, P(AB)=0.2$, find $P(B|A)$.",
      angle: "canonical",
      unseen: true,
      explicit_worked_example_mode: false,
      mastery_tier: "unseen",
      current_step_index: 0,
      total_steps: 1,
      completed_step_ids: [],
      hint_levels_used: {},
      concept_rubric: [],
      completed: false,
      independent_pass: false,
      cbm_required: true,
      can_use_hints: false,
      visualizer_engine: "none",
      visualizer_template_id: "",
      steps: [
        {
          step_id: "st1",
          step_index: 1,
          kc_id: "u_prob.u01.c1",
          prompt_zh: "选择正确结果",
          prompt_en: "Select the result",
          answer_type: "choice",
          options: { A: "0.4", B: "0.1" },
          quantity_kind: "default",
          enforce_target_unit: false,
          unit_suffix: null,
          completed: false,
          hint_level_used: 0,
          max_hints: 0,
          action_zh: "套用条件概率定义",
          why_zh: "样本空间缩小到事件 A",
          worked_answer: null,
        },
      ],
    };

    const mockSubmit = vi.fn(async (): Promise<StepSubmitResponse> => ({
      session_id: "sess_variant_1",
      step_id: "st1",
      step_index: 1,
      is_correct: true,
      sub_scaffold_correct: null,
      hint_level_used: 0,
      misconception_code: "",
      misconception_tag_zh: "",
      bridge_zh: "",
      bridge_en: "",
      feedback_zh: "全部步骤已完成！",
      feedback_en: "All steps completed!",
      grading_tier: "deterministic",
      next_step_index: 1,
      session_completed: true,
      independent_pass: true,
      mastery_updated: true,
      mastery_tier: "provisional_mastered",
      verified_attempts_incremented: true,
      phase: "p5_l2_transfer",
      rollback_target_phase: "",
      rollback_step_index: null,
      confidence: "certain",
      cbm_quadrant: "calibrated_hit",
      exam_variants: {
        topic: "条件概率",
        subject_id: "u_prob",
        discipline_family: "math",
        language: "zh",
        variants: [
          {
            variant_id: "v1",
            variant_index: 1,
            title: "逆向求交事件概率",
            change_point: "改为已知 $P(B|A)$ 反求 $P(AB)$",
            opening_move: "先写乘法公式 $P(AB)=P(A)P(B|A)$",
            common_trap: "把条件事件与结果事件顺序写反",
            difficulty: "foundation",
            question_type: "inverse_design",
          },
          {
            variant_id: "v2",
            variant_index: 2,
            title: "全概率联合贝叶斯",
            change_point: "加入完备事件组划分并反推后验概率",
            opening_move: "先画树状图分母写全概率展开",
            common_trap: "漏掉基础率导致后验偏高",
            difficulty: "standard",
            question_type: "calculation",
          },
          {
            variant_id: "v3",
            variant_index: 3,
            title: "含参独立性判定",
            change_point: "引入未知参数 $p$ 判定何时 $A,B$ 独立",
            opening_move: "令 $P(B|A)=P(B)$ 列参数方程",
            common_trap: "把互斥与独立混淆",
            difficulty: "challenge",
            question_type: "parameter_range",
          },
        ],
      },
    }));

    render(
      <StepScaffoldCard
        pathId="path_prob"
        session={session}
        onSubmitStep={mockSubmit}
      />,
    );

    // Wait for initial async policy/pack effects to settle, then choose A + CBM certain + submit
    await waitFor(() => {
      expect(screen.getByTestId("step-l2-cbm-certain")).toBeTruthy();
    });
    fireEvent.click(screen.getByText("0.4"));
    fireEvent.click(screen.getByTestId("step-l2-cbm-certain"));
    fireEvent.click(screen.getByTestId("step-submit-btn"));

    await waitFor(() => {
      expect(screen.getByTestId("step-scaffold-completed-banner")).toBeTruthy();
      expect(screen.getByTestId("step-exam-variants-slot")).toBeTruthy();
    });
  });
});
