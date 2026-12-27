import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import appEn from "@/locales/en/app.json";
import { StepScaffoldCard } from "@/components/space/learning/StepScaffoldCard";
import { ReviewFeedback } from "@/components/learning/practice/session/ReviewFeedback";
import type { StepScaffoldSessionResponse } from "@/lib/learning-api";

const mocks = vi.hoisted(() => ({
  getGuidancePolicy: vi.fn(),
  revealWorkedExample: vi.fn(),
  fetchOfflineKcPack: vi.fn(),
}));

vi.mock("next/dynamic", () => ({
  default: () => {
    const MockDynamic = (props: Record<string, unknown>) => (
      <div data-testid="mock-dynamic-panel" data-entry-id={String(props.entryId ?? "")} />
    );
    return MockDynamic;
  },
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

vi.mock("@/features/pedagogy/transport/guidance-policy-api", async (orig) => {
  const actual = await orig<typeof import("@/features/pedagogy/transport/guidance-policy-api")>();
  return {
    ...actual,
    getGuidancePolicy: mocks.getGuidancePolicy,
    revealWorkedExample: mocks.revealWorkedExample,
  };
});

vi.mock("@/lib/learning-api", async (orig) => {
  const actual = await orig<typeof import("@/lib/learning-api")>();
  return {
    ...actual,
    fetchOfflineKcPack: mocks.fetchOfflineKcPack,
  };
});

function makeL0Session(): StepScaffoldSessionResponse {
  return {
    session_id: "sess_l0_progressive",
    path_id: "path_h_math",
    problem_id: "prob_l0_1",
    atlas_kc_id: "h_math.u01.t01.s01",
    subject_id: "h_math",
    unit_id: "u01",
    kc_name_zh: "二次函数顶点式配方法",
    mode: "L0",
    phase: "p3_l0_demo",
    discipline_family: "math",
    mastery_tier: "unseen",
    stem_zh: "将 $f(x)=x^2-4x+7$ 化为顶点式。",
    stem_en: "Complete the square for $f(x)=x^2-4x+7$.",
    angle: "standard",
    unseen: false,
    explicit_worked_example_mode: true,
    can_use_hints: false,
    cbm_required: false,
    current_step_index: 0,
    total_steps: 3,
    completed_step_ids: [],
    hint_levels_used: {},
    steps: [
      {
        step_id: "s1",
        step_index: 1,
        kc_id: "h_math.u01.t01.s01",
        prompt_zh: "提取一次项系数的一半",
        prompt_en: "Halve the linear coefficient",
        answer_type: "numeric",
        options: [],
        quantity_kind: "default",
        enforce_target_unit: false,
        unit_suffix: null,
        completed: false,
        hint_level_used: 0,
        max_hints: 0,
        action_zh: "一次项系数为 -4，一半是 -2。",
        why_zh: "为了凑出完全平方项。",
        worked_answer: "-2",
      },
      {
        step_id: "s2",
        step_index: 2,
        kc_id: "h_math.u01.t01.s01",
        prompt_zh: "补上并减去平方项",
        prompt_en: "Add and subtract the square",
        answer_type: "numeric",
        options: [],
        quantity_kind: "default",
        enforce_target_unit: false,
        unit_suffix: null,
        completed: false,
        hint_level_used: 0,
        max_hints: 0,
        action_zh: "写成 (x - 2)^2 - 4 + 7。",
        why_zh: "保持表达式恒等。",
        worked_answer: "(x-2)^2 - 4 + 7",
      },
      {
        step_id: "s3",
        step_index: 3,
        kc_id: "h_math.u01.t01.s01",
        prompt_zh: "合并常数项得到顶点式",
        prompt_en: "Combine constants",
        answer_type: "numeric",
        options: [],
        quantity_kind: "default",
        enforce_target_unit: false,
        unit_suffix: null,
        completed: false,
        hint_level_used: 0,
        max_hints: 0,
        action_zh: "合并常数项 -4 + 7 = 3。",
        why_zh: "读出顶点坐标 (2, 3)。",
        worked_answer: "(x-2)^2 + 3",
      },
    ],
    concept_rubric: [],
    completed: false,
    independent_pass: false,
    visualizer_engine: "",
    visualizer_template_id: "",
  };
}

describe("Wave 2 Study Loop & Photomath-style Progressive Step Reveal", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const i18n = initI18n("en");
    i18n.addResourceBundle("en", "app", appEn, true, true);
    mocks.getGuidancePolicy.mockResolvedValue({
      mode: "guided_flexible",
      strict_lock: false,
      worked_demo_locked: false,
    });
    mocks.fetchOfflineKcPack.mockResolvedValue(null);
  });

  afterEach(() => {
    cleanup();
  });

  it("shows each explanation once in a demo, keeping a distinct reason", async () => {
    const session = makeL0Session();
    session.steps[0].why_zh = session.steps[0].action_zh;
    render(<StepScaffoldCard pathId="path_h_math" session={session} />);
    await waitFor(() => expect(mocks.fetchOfflineKcPack).toHaveBeenCalled());
    const first = screen.getByTestId("worked-demo-step-open-1");
    expect(first.textContent?.split(session.steps[0].action_zh)).toHaveLength(2);
    fireEvent.click(screen.getByTestId("worked-demo-toggle-all-btn"));
    expect(screen.getByTestId("worked-demo-step-open-2")).toHaveTextContent(
      session.steps[1].why_zh,
    );
  });

  it("reads legacy worked steps and still withholds the answer until the last step", async () => {
    mocks.revealWorkedExample.mockResolvedValueOnce({
      session_id: "sess_l1_ex",
      worked_example_steps: [
        { step_index: 1, title_zh: "化简", body_zh: "等号两边减去三。" },
        { step_index: 2, title_zh: "求解", pitfall_note_zh: "记得除以二。" },
      ],
      final_answer_zh: "解为二。",
    });
    const session = {
      ...makeL0Session(),
      session_id: "sess_l1_ex",
      mode: "L1" as const,
      phase: "p4_l1_scaffold" as const,
      explicit_worked_example_mode: false,
      can_use_hints: true,
    };
    render(<StepScaffoldCard pathId="path_h_math" session={session} />);
    await waitFor(() => expect(mocks.fetchOfflineKcPack).toHaveBeenCalled());
    fireEvent.click(await screen.findByTestId("step-reveal-worked-example-btn"));
    const panel = await screen.findByTestId("step-worked-example-panel");
    expect(panel).toHaveTextContent("等号两边减去三。");
    expect(panel).not.toHaveTextContent("记得除以二。");
    expect(panel).not.toHaveTextContent("解为二。");
    fireEvent.click(screen.getByTestId("step-worked-example-next-btn"));
    expect(panel).toHaveTextContent("记得除以二。");
    expect(screen.getByTestId("step-worked-example-final-answer")).toHaveTextContent("解为二。");
  });

  it("keeps the result and real cautions without restating a paragraph or sentence", async () => {
    const reason = "每个输出值只能对应一个输入值。";
    mocks.revealWorkedExample.mockResolvedValueOnce({
      session_id: "sess_l1_ex",
      worked_example_steps: [
        {
          step_index: 1,
          title_zh: "什么时候能唯一反解？",
          derivation_markdown: reason + "\n\n参考结果：严格单调。",
          pitfall_note_zh: reason,
        },
        {
          step_index: 2,
          title_zh: "两段同方向吗？",
          derivation_markdown: "两段方向相反。因此不能合并。",
          pitfall_note_zh: "两段方向相反。",
        },
        {
          step_index: 3,
          title_zh: "检查拼接点。",
          derivation_markdown: "检查拼接点。",
          pitfall_note_zh: "还要核对左右极限。",
        },
      ],
      final_answer_markdown: "不一定。",
    });
    const session = {
      ...makeL0Session(),
      session_id: "sess_l1_ex",
      mode: "L1" as const,
      phase: "p4_l1_scaffold" as const,
      explicit_worked_example_mode: false,
      can_use_hints: true,
    };
    render(<StepScaffoldCard pathId="path_h_math" session={session} />);
    await waitFor(() => expect(mocks.fetchOfflineKcPack).toHaveBeenCalled());
    fireEvent.click(await screen.findByTestId("step-reveal-worked-example-btn"));
    const panel = await screen.findByTestId("step-worked-example-panel");
    expect(panel.textContent?.split(reason)).toHaveLength(2);
    expect(panel).toHaveTextContent("参考结果：严格单调。");
    expect(panel).not.toHaveTextContent("还要核对左右极限。");
    fireEvent.click(screen.getByTestId("step-worked-example-toggle-all-btn"));
    expect(panel.textContent?.split("两段方向相反。")).toHaveLength(2);
    expect(panel).toHaveTextContent("因此不能合并。");
    expect(panel.textContent?.split("检查拼接点。")).toHaveLength(2);
    expect(panel).toHaveTextContent("还要核对左右极限。");
    expect(panel).toHaveTextContent("不一定。");
  });

  it("reveals L0 Worked Demo step by step (Photomath-style) with next, direct-jump, and show-all controls", async () => {
    render(<StepScaffoldCard pathId="path_h_math" session={makeL0Session()} />);
    await waitFor(() => expect(mocks.getGuidancePolicy).toHaveBeenCalled());

    expect(screen.getByTestId("step-scaffold-worked-demo")).toBeInTheDocument();
    expect(screen.getByTestId("worked-demo-step-open-1")).toBeInTheDocument();
    expect(screen.queryByTestId("worked-demo-step-open-2")).toBeNull();
    expect(screen.queryByTestId("worked-demo-step-open-3")).toBeNull();
    expect(screen.getByTestId("worked-demo-reveal-step-2")).toBeInTheDocument();
    expect(screen.getByTestId("worked-demo-reveal-step-3")).toBeInTheDocument();

    // Advance 1 step via Continue button
    fireEvent.click(screen.getByTestId("worked-demo-next-step-btn"));
    expect(screen.getByTestId("worked-demo-step-open-2")).toBeInTheDocument();
    expect(screen.queryByTestId("worked-demo-step-open-3")).toBeNull();

    // Click Step 3 row directly to reveal through Step 3
    fireEvent.click(screen.getByTestId("worked-demo-reveal-step-3"));
    expect(screen.getByTestId("worked-demo-step-open-3")).toBeInTheDocument();
    expect(screen.queryByTestId("worked-demo-next-step-btn")).toBeNull();

    // Collapse back to Step 1 and expand all again
    fireEvent.click(screen.getByTestId("worked-demo-toggle-all-btn"));
    expect(screen.queryByTestId("worked-demo-step-open-2")).toBeNull();
    fireEvent.click(screen.getByTestId("worked-demo-toggle-all-btn"));
    expect(screen.getByTestId("worked-demo-step-open-3")).toBeInTheDocument();
  });

  it("reveals Zero-Shame workedExample steps progressively and gates final answer until all steps are revealed", async () => {
    mocks.revealWorkedExample.mockResolvedValueOnce({
      session_id: "sess_l1_ex",
      worked_example_steps: [
        {
          step_index: 1,
          title_zh: "Step 1: Isolate 2x",
          derivation_markdown: "Subtract 3 from both sides.",
          body_zh: "Stale legacy text",
          formula_latex: "2x = 4",
          pitfall_note_zh: "Flip the sign when moving +3.",
        },
        {
          step_index: 2,
          title_zh: "Step 2: Divide by 2",
          derivation_markdown: "Divide both sides by 2.",
          formula_latex: "x = 2",
          pitfall_note_zh: "",
        },
      ],
      final_answer_markdown: "Final Answer: x = 2",
      final_answer_zh: "Stale legacy answer",
      remix_available: true,
      recommended_remix_seed: 7,
    });

    const l1Session = {
      ...makeL0Session(),
      session_id: "sess_l1_ex",
      mode: "L1" as const,
      phase: "p4_l1_scaffold" as const,
      explicit_worked_example_mode: false,
      can_use_hints: true,
    };

    render(<StepScaffoldCard pathId="path_h_math" session={l1Session} />);

    fireEvent.click(await screen.findByTestId("step-reveal-worked-example-btn"));
    expect(await screen.findByTestId("step-worked-example-panel")).toBeInTheDocument();
    expect(screen.getByTestId("step-worked-example-reveal-2")).toBeInTheDocument();
    expect(screen.queryByTestId("step-worked-example-final-answer")).toBeNull();

    // Step forward reveals Step 2 and unlocks the final answer
    fireEvent.click(screen.getByTestId("step-worked-example-next-btn"));
    expect(screen.queryByTestId("step-worked-example-reveal-2")).toBeNull();
    const panel = screen.getByTestId("step-worked-example-panel");
    expect(panel).not.toHaveTextContent("Stale legacy");
    expect(panel).toHaveTextContent("Subtract 3 from both sides.");
    expect(screen.getByTestId("step-worked-example-final-answer")).toHaveTextContent("x = 2");
    await waitFor(() => expect(mocks.fetchOfflineKcPack).toHaveBeenCalled());
  });

  it("surfaces 1-click isomorphic transfer button above the collapsed deep-diagnosis drawer on 1st wrong answer", () => {
    const i18n = initI18n("en");
    const setActiveRemediation = vi.fn<
      React.Dispatch<React.SetStateAction<"none" | "ladder" | "micro" | "transfer">>
    >();

    const baseProps = {
      activeRemediation: "none" as "none" | "ladder" | "micro" | "transfer",
      answer: "A",
      answerInputRef: { current: null },
      appealBusy: false,
      appealNote: "",
      appealOpen: false,
      appealReason: "other" as const,
      appealSaved: null,
      assessmentModality: "stem_symbolic" as const,
      busy: false,
      checkMisconception: null,
      checkModality: "stem_symbolic" as const,
      checkPrereqRootCause: null,
      confidence: null,
      correct: false,
      entry: {
        id: 42,
        question_id: "q_42",
        question: "Find derivative of sin(3x)",
        question_type: "choice",
        subject_id: "u_calc",
        knowledge_point_id: "u_calc.u02.t01.s1",
      } as never,
      error: "",
      handleSuspendLeech: vi.fn(),
      i18n,
      id: 42,
      ladderCleared: false,
      language: "en",
      leechSuspending: false,
      multi: false,
      pyodideSandboxReport: null,
      question: { state: { lapses: 0 } } as never,
      reference: { correct_answer: "3cos(3x)", explanation: "Use chain rule." } as never,
      setActiveRemediation,
      setAppealNote: vi.fn(),
      setAppealOpen: vi.fn(),
      setAppealReason: vi.fn(),
      setCorrect: vi.fn(),
      setLadderCleared: vi.fn(),
      setRevealed: vi.fn(),
      setTransferVerdict: vi.fn(),
      sourceMaterialHref: "",
      submitAppeal: vi.fn(),
      t: ((k: string) => k) as never,
      workspaceId: "ws-main",
    };

    const { rerender } = render(<ReviewFeedback {...baseProps} />);

    const quickBar = screen.getByTestId("wrong-answer-quick-transfer-bar");
    const transferBtn = screen.getByTestId("open-isomorphic-transfer-btn");
    const drawer = screen.getByTestId("deep-diagnosis-drawer") as HTMLDetailsElement;

    // 1-click transfer button is OUTSIDE and ABOVE the collapsed deep-diagnosis drawer
    expect(drawer.open).toBe(false);
    expect(drawer.contains(transferBtn)).toBe(false);
    expect(
      quickBar.compareDocumentPosition(drawer) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();

    fireEvent.click(transferBtn);
    expect(setActiveRemediation).toHaveBeenCalledWith("transfer");

    rerender(<ReviewFeedback {...baseProps} activeRemediation="transfer" />);
    expect(screen.getByTestId("wrong-answer-isomorphic-panel")).toBeInTheDocument();
    expect((screen.getByTestId("deep-diagnosis-drawer") as HTMLDetailsElement).open).toBe(false);
  });
});
