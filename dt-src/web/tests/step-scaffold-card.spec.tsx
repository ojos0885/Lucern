import React from "react";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import phase1En from "@/locales/en/app.json";
import { StepScaffoldCard } from "@/components/space/learning/StepScaffoldCard";
import type {
  StepHintRequest,
  StepHintResponse,
  StepScaffoldSessionResponse,
  StepSubmitRequest,
  StepSubmitResponse,
} from "@/lib/learning-api";

beforeAll(() => {
  const i18n = initI18n("en");
  i18n.addResourceBundle("en", "app", phase1En, true, true);
});

afterEach(() => {
  cleanup();
});

const INTERNAL_TERM_RE =
  /\b(KST|BKT|FSRS|CBM|L0|L1|L2|univ_stem|sub_kc_id|dedicated_verified|m0_foundation_gaps|jm_linear_sign_flip)\b/;

function makeL1Session(
  overrides: Partial<StepScaffoldSessionResponse> = {},
): StepScaffoldSessionResponse {
  return {
    session_id: "sess_l1_001",
    path_id: "path_j_math",
    problem_id: "prob_001",
    atlas_kc_id: "j_math.u03.t01.s01",
    subject_id: "j_math",
    unit_id: "u03",
    kc_name_zh: "一元一次方程移项求解",
    mode: "L1",
    phase: "p4_l1_scaffold",
    discipline_family: "math",
    mastery_tier: "practiced_assisted",
    stem_zh: "解方程：$2x + 3 = 7$，请分步求解 $x$。",
    stem_en: "Solve the equation step by step: $2x + 3 = 7$.",
    angle: "standard",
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
        step_id: "s1",
        step_index: 1,
        kc_id: "j_math.u03.t01.s01",
        prompt_zh: "移项得到 $2x =$ 多少？",
        prompt_en: "Move constant to the right: $2x = ?$",
        answer_type: "numeric",
        options: [],
        quantity_kind: "default",
        enforce_target_unit: false,
        unit_suffix: null,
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
        kc_id: "j_math.u03.t01.s01",
        prompt_zh: "两边同除以 $2$，得到 $x =$ ？",
        prompt_en: "Divide both sides by $2$: $x = ?$",
        answer_type: "numeric",
        options: [],
        quantity_kind: "default",
        enforce_target_unit: false,
        unit_suffix: null,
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
    ...overrides,
  };
}

describe("StepScaffoldCard", () => {
  it("keeps related worked examples separate and identifies the actual stem", () => {
    const session = makeL1Session();
    session.kaoyan_enrichment = {
      kc_id: session.atlas_kc_id,
      step0_trees: [{
        item_id: "other", stem_zh: "求余弦函数的导数",
        step0_visual_signal_zh: "unrelated hint", chosen_route_zh: "trig",
      }],
      traps: [],
      multi_method_cards: [{
        card_id: "other-1", mini_example_stem_zh: "求余弦函数的导数",
        standard_method_zh: "use the sine", fast_shortcut_zh: "differentiate",
      }, {
        card_id: "bad-kc", sub_kc_id: "foreign", mini_example_stem_zh: session.stem_zh,
        standard_method_zh: "wrong topic", fast_shortcut_zh: "wrong topic",
      }],
      step0_count: 1, trap_count: 0, multi_method_count: 2,
    };
    render(<StepScaffoldCard pathId={session.path_id} session={session} />);
    expect(screen.queryByText("unrelated hint")).toBeNull();
    const toggle = screen.getByTestId("step-kaoyan-multi-method-toggle");
    expect(toggle).toHaveTextContent(/related example/i);
    fireEvent.click(toggle);
    const panel = screen.getByTestId("step-kaoyan-multi-method-panel");
    expect(panel).toHaveTextContent("求余弦函数的导数");
    expect(panel).toHaveTextContent("use the sine");
    expect(panel).not.toHaveTextContent("wrong topic");
  });

  it("prefers the matching method and keeps independent checks free of shortcuts", () => {
    const session = makeL1Session();
    session.kaoyan_enrichment = {
      kc_id: session.atlas_kc_id,
      step0_trees: [], traps: [],
      multi_method_cards: [
        { card_id: "other", mini_example_stem_zh: "Another problem",
          standard_method_zh: "wrong example", fast_shortcut_zh: "no" },
        { card_id: "target", mini_example_stem_zh: session.stem_zh,
          standard_method_zh: "matching method", fast_shortcut_zh: "shortcut" },
      ],
      step0_count: 0, trap_count: 0, multi_method_count: 2,
    };
    const { rerender } = render(<StepScaffoldCard pathId={session.path_id} session={session} />);
    fireEvent.click(screen.getByTestId("step-kaoyan-multi-method-toggle"));
    const panel = screen.getByTestId("step-kaoyan-multi-method-panel");
    expect(panel).toHaveTextContent("matching method");
    expect(panel).not.toHaveTextContent("wrong example");
    rerender(<StepScaffoldCard pathId={session.path_id}
      session={{ ...session, session_id: "transfer", mode: "L2", can_use_hints: false }} />);
    expect(screen.queryByTestId("step-kaoyan-multi-method-toggle")).toBeNull();
  });

  it("sends only the visible problem, current step and its own submitted mistake", async () => {
    const { scaffoldFollowup } = await import("@/components/space/learning/scaffold-follow-up");
    const session = makeL1Session();
    session.steps[0].worked_answer = "hidden-key";
    session.steps[1].prompt_zh = "hidden-next-step";
    const attempt = { session_id: session.session_id, step_id: "s1", answer: "10" };
    const snapshot = (card = session, step = attempt) =>
      scaffoldFollowup(card, "path_j_math", session.atlas_kc_id, "zh", step);
    const current = snapshot();
    expect(current?.question).toContain(session.stem_zh);
    expect(current?.question).toContain(session.steps[0].prompt_zh);
    expect(current).toMatchObject({ step_id: "s1", user_answer: "10", is_correct: false });
    expect(JSON.stringify(current)).not.toMatch(/hidden-key|hidden-next-step|worked_answer/);
    expect(snapshot({ ...session, path_id: "other" })).toBeUndefined();
    expect(snapshot({ ...session, atlas_kc_id: "other" })).toBeUndefined();
    expect(snapshot({ ...session, session_id: "remix" })?.user_answer).toBeUndefined();
    expect(snapshot(session, { ...attempt, step_id: "s2" })?.user_answer).toBeUndefined();
    session.steps[0].completed = true;
    session.current_step_index = 1;
    const next = snapshot();
    expect(next?.step_id).toEqual("s2");
    expect(next?.user_answer).toBeUndefined();
    expect(next?.question).not.toContain(session.steps[0].prompt_zh);
    expect(next?.question).toContain("hidden-next-step");
    expect(scaffoldFollowup(session, session.path_id, session.atlas_kc_id, "en", null)?.question)
      .toContain(session.stem_en);
  });

  it.each(["m", "m²", "N", null])(
    "uses the subquestion's own unit (%s) independently of the main step",
    async (unit) => {
      const session = makeL1Session();
      session.steps[0].hint_level_used = 1;
      session.steps[0].unit_suffix = "Pa";
      const onRequestHint = async (req: StepHintRequest): Promise<StepHintResponse> => ({
        session_id: req.session_id,
        step_id: req.step_id,
        step_index: 1,
        level: 2,
        kind: "sub_scaffold",
        prompt_zh: "这次测量的读数是多少？",
        prompt_en: "What value did you measure?",
        sub_answer_type: "numeric",
        sub_options: [],
        quantity_kind: "default",
        enforce_target_unit: unit !== null,
        unit_suffix: unit,
        sub_answer_checked: false,
        sub_answer_correct: null,
        worked_step: null,
        why_zh: "",
        hint_level_used: 2,
        mastery_blocked: true,
      });
      render(
        <StepScaffoldCard pathId="path_j_math" session={session} onRequestHint={onRequestHint} />,
      );
      fireEvent.click(screen.getByTestId("step-hint-btn"));
      const form = await screen.findByTestId("step-hint-sub-scaffold");
      const input = within(form).getByRole("textbox");
      expect(form).not.toHaveTextContent("Pa");
      if (unit) {
        expect(within(form).getByText(unit)).toBeVisible();
        expect(input).toHaveAccessibleDescription(unit);
      } else {
        expect(input).not.toHaveAttribute("aria-describedby");
      }
      expect(input).toHaveAccessibleName("What value did you measure?");
    },
  );

  it.each([
    {
      label: "an opening reason followed by a distinct result",
      prompt: "先看单调性。 对应结论为“可逆”。",
      work: "先看单调性。 对应结论为“可逆”。",
      why: "先看单调性。",
      unique: ["先看单调性。", "对应结论为“可逆”。"],
      formulaCount: 0,
    },
    {
      label: "a partial numerical match that must not suppress the reason",
      prompt: "取值为 0.15 米。",
      work: "取值为 0.15 米。",
      why: "取值为 0.1 米时要重新计算。",
      unique: ["取值为 0.15 米。", "取值为 0.1 米时要重新计算。"],
      formulaCount: 0,
    },
    {
      label: "one worked solution with a separate follow-up",
      prompt: "先算 $7-3$。\n\n再看小问的理由。",
      work: " 先算 $7-3$。\r\n\r\n再看小问的理由。 ",
      why: "两边要减去同一个数。",
      unique: ["先算", "再看小问的理由。", "两边要减去同一个数。"],
      formulaCount: 1,
    },
    {
      label: "a reason already included as a whole paragraph",
      prompt: "移项。\n\n等式两边同减。",
      work: "移项。\n\n等式两边同减。",
      why: "等式两边同减。",
      unique: ["移项。", "等式两边同减。"],
      formulaCount: 0,
    },
    {
      label: "distinct instructions, computation and justification",
      prompt: "先算 $7-3$。",
      english: "Subtract the same number from each side.",
      work: "合并后 $2x=4$。",
      why: "合并后 $2x=4$，再除以二。",
      unique: ["Subtract the same number", "再除以二。"],
      formulaCount: 2,
    },
    {
      label: "a prompt-only solution with a reason",
      prompt: "把未知数放到左边。",
      work: null,
      why: "保持等式成立。",
      unique: ["把未知数放到左边。", "保持等式成立。"],
      formulaCount: 0,
    },
  ])("shows $label without declaring completion", async (example) => {
    const session = makeL1Session();
    session.steps[0].hint_level_used = 2;
    const onRequestHint = async (req: StepHintRequest): Promise<StepHintResponse> => ({
      session_id: req.session_id,
      step_id: req.step_id,
      step_index: 1,
      level: 3,
      kind: "worked_step",
      prompt_zh: example.prompt,
      prompt_en: "english" in example ? example.english ?? "" : "",
      sub_answer_type: "",
      sub_options: [],
      quantity_kind: "default",
      enforce_target_unit: false,
      unit_suffix: null,
      sub_answer_checked: null,
      sub_answer_correct: null,
      worked_step: example.work,
      why_zh: example.why,
      hint_level_used: 3,
      mastery_blocked: true,
    });
    render(
      <StepScaffoldCard pathId="path_j_math" session={session} onRequestHint={onRequestHint} />,
    );
    fireEvent.click(screen.getByTestId("step-hint-btn"));
    const panel = await screen.findByTestId("step-hint-panel-level-3");
    for (const fragment of example.unique) {
      expect((panel.textContent ?? "").split(fragment)).toHaveLength(2);
    }
    expect(panel.querySelectorAll(".katex")).toHaveLength(example.formulaCount);
    expect(within(panel).getByTestId("step-hint-assisted-note")).toHaveTextContent(
      "solve it on your own",
    );
  });

  it("renders 5-beat dots, 5-state mastery badge, reading-tier KaTeX stem, and zero internal terms", () => {
    const { container } = render(
      <StepScaffoldCard pathId="path_j_math" session={makeL1Session()} />,
    );

    expect(screen.getByTestId("phase-dot-p1_hook")).toBeInTheDocument();
    expect(screen.getByTestId("phase-dot-p4_l1_scaffold")).toHaveAttribute(
      "aria-current",
      "step",
    );
    expect(screen.getByTestId("phase-dot-p5_l2_transfer")).toBeInTheDocument();
    expect(screen.getByTestId("step-scaffold-mastery-badge")).toHaveTextContent(
      "Practiced with hints",
    );

    const stem = screen.getByTestId("step-scaffold-stem");
    expect(stem.className).toContain("text-[17px]");
    expect(stem.className).toContain("leading-[1.75]");
    expect(stem.className).toContain("max-w-[68ch]");
    expect(container.querySelectorAll(".katex").length).toBeGreaterThan(0);
    expect(container.textContent ?? "").not.toMatch(INTERNAL_TERM_RE);
  });

  it("supports progressive Hints 1 -> interactive Hint 2 sub-scaffold -> Hint 3 and gentle misconception remediation", async () => {
    const onRequestHint = vi.fn(
      async (req: StepHintRequest): Promise<StepHintResponse> => {
        if (req.level === 1) {
          return {
            session_id: req.session_id,
            step_id: req.step_id,
            step_index: 1,
            level: 1,
            kind: "text_hint",
            prompt_zh: "把常数项移到等号右边时记得变号。",
            prompt_en: "Remember to flip the sign when moving +3 across =.",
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
          };
        }
        if (req.level === 2) {
          return {
            session_id: req.session_id,
            step_id: req.step_id,
            step_index: 1,
            level: 2,
            kind: "sub_scaffold",
            prompt_zh: "先算 $7 - 3 = ?$",
            prompt_en: "First compute $7 - 3 = ?$",
            sub_answer_type: "numeric",
            sub_options: [],
            quantity_kind: "default",
            enforce_target_unit: false,
            unit_suffix: null,
            sub_answer_checked: req.sub_answer != null,
            sub_answer_correct: req.sub_answer === "4" ? true : req.sub_answer ? false : null,
            worked_step: null,
            why_zh: "",
            hint_level_used: 2,
            mastery_blocked: true,
          };
        }
        return {
          session_id: req.session_id,
          step_id: req.step_id,
          step_index: 1,
          level: 3,
          kind: "worked_step",
          prompt_zh: "本步参考做法",
          prompt_en: "Worked step",
          sub_answer_type: "",
          sub_options: [],
          quantity_kind: "default",
          enforce_target_unit: false,
          unit_suffix: null,
          sub_answer_checked: null,
          sub_answer_correct: null,
          worked_step: "$2x = 7 - 3 = 4$",
          why_zh: "两边同时减去 3 保持等式成立",
          hint_level_used: 3,
          mastery_blocked: true,
        };
      },
    );

    const onSubmitStep = vi.fn(
      async (req: StepSubmitRequest): Promise<StepSubmitResponse> => {
        if (req.answer === "10") {
          return {
            session_id: req.session_id,
            step_id: req.step_id,
            step_index: 1,
            is_correct: false,
            sub_scaffold_correct: null,
            hint_level_used: 0,
            misconception_code: "jm_linear_sign_flip",
            misconception_tag_zh: "移项未变号",
            bridge_zh: "移项时要改变符号：$7 - 3 = 4$，不是 $7 + 3$。",
            bridge_en: "Flip the sign when moving +3 across =: $7 - 3 = 4$.",
            feedback_zh: "",
            feedback_en: "",
            grading_tier: "symbolic",
            next_step_index: 0,
            session_completed: false,
            independent_pass: false,
            mastery_updated: false,
            mastery_tier: "practiced_assisted",
            verified_attempts_incremented: false,
            phase: "p4_l1_scaffold",
            rollback_target_phase: "",
            rollback_step_index: null,
            confidence: null,
            cbm_quadrant: "",
          };
        }
        return {
          session_id: req.session_id,
          step_id: req.step_id,
          step_index: 1,
          is_correct: true,
          sub_scaffold_correct: null,
          hint_level_used: 3,
          misconception_code: "",
          misconception_tag_zh: "",
          bridge_zh: "",
          bridge_en: "",
          feedback_zh: "",
          feedback_en: "",
          grading_tier: "symbolic",
          next_step_index: 1,
          session_completed: false,
          independent_pass: false,
          mastery_updated: true,
          mastery_tier: "practiced_assisted",
          verified_attempts_incremented: false,
          phase: "p4_l1_scaffold",
          rollback_target_phase: "",
          rollback_step_index: null,
          confidence: null,
          cbm_quadrant: "",
        };
      },
    );

    const { container } = render(
      <StepScaffoldCard
        pathId="path_j_math"
        session={makeL1Session()}
        onRequestHint={onRequestHint}
        onSubmitStep={onSubmitStep}
      />,
    );

    // Wrong answer shows gentle bridge without exposing raw misconception_code
    fireEvent.change(screen.getByTestId("step-answer-input"), {
      target: { value: "10" },
    });
    fireEvent.click(screen.getByTestId("step-submit-btn"));
    const callout = await screen.findByTestId("step-remediation-callout");
    expect(callout).toHaveTextContent("Flip the sign when moving +3 across =");
    expect(container.textContent ?? "").not.toContain("jm_linear_sign_flip");

    // Hint 1
    fireEvent.click(screen.getByTestId("step-hint-btn"));
    expect(await screen.findByTestId("step-hint-panel-level-1")).toBeInTheDocument();

    // Hint 2 interactive sub-scaffold
    fireEvent.click(screen.getByTestId("step-hint-btn"));
    await screen.findByTestId("step-hint-sub-scaffold");
    fireEvent.change(screen.getByTestId("step-sub-answer-input"), {
      target: { value: "4" },
    });
    fireEvent.click(screen.getByTestId("step-sub-verify-btn"));
    expect(await screen.findByTestId("step-sub-feedback")).toHaveTextContent(
      "That's right. Now try the step above.",
    );

    // Editing invalidates the old mark. IME confirmation is not a submit.
    const subInput = screen.getByTestId("step-sub-answer-input");
    fireEvent.change(subInput, { target: { value: "5" } });
    expect(screen.queryByTestId("step-sub-feedback")).not.toBeInTheDocument();
    const count = onRequestHint.mock.calls.length;
    fireEvent.keyDown(subInput, { key: "Enter", isComposing: true });
    expect(onRequestHint).toHaveBeenCalledTimes(count);
    fireEvent.keyDown(subInput, { key: "Enter" });
    expect(screen.getByTestId("step-hint-btn")).toBeDisabled();
    fireEvent.keyDown(document, { key: "h" });
    expect(onRequestHint).toHaveBeenCalledTimes(count + 1);
    expect(onSubmitStep).toHaveBeenCalledTimes(1);
    expect(await screen.findByTestId("step-sub-feedback")).toHaveTextContent(
      "Take another look",
    );

    // Hint 3 worked step + assisted mastery note
    fireEvent.click(screen.getByTestId("step-hint-btn"));
    expect(await screen.findByTestId("step-hint-assisted-note")).toBeInTheDocument();

    const exhausted = onRequestHint.mock.calls.length;
    fireEvent.keyDown(document, { key: "h" });
    expect(onRequestHint).toHaveBeenCalledTimes(exhausted);

    // Correct step 1 submission collapses step 1 into green check row and advances to step 2
    expect(screen.getByTestId("step-scaffold-progress")).toHaveTextContent(
      "Step 1 of 2",
    );
    fireEvent.change(screen.getByTestId("step-answer-input"), {
      target: { value: "4" },
    });
    fireEvent.click(screen.getByTestId("step-submit-btn"));
    expect(await screen.findByTestId("step-completed-row-1")).toBeInTheDocument();
    expect(screen.getByTestId("step-active-panel-2")).toBeInTheDocument();
    expect(screen.getByTestId("step-scaffold-progress")).toHaveTextContent(
      "Step 2 of 2",
    );
  });

  it("tracks 0-based multi-step progress (1->2->3 of 3), wires L1->L2 transition, and guards transfer state", async () => {
    const base = makeL1Session();
    const threeStepSession = makeL1Session({
      current_step_index: 0,
      total_steps: 3,
      steps: [
        base.steps[0],
        base.steps[1],
        {
          ...base.steps[1],
          step_id: "s3",
          step_index: 3,
          prompt_zh: "检验解是否正确",
          prompt_en: "Verify the solution",
        },
      ],
    });

    const onStartMode = vi.fn();
    let stepCalls = 0;
    const onSubmitStep = vi.fn(
      async (req: StepSubmitRequest): Promise<StepSubmitResponse> => {
        stepCalls += 1;
        return {
          session_id: req.session_id,
          step_id: req.step_id,
          step_index: stepCalls,
          is_correct: true,
          sub_scaffold_correct: null,
          hint_level_used: 1,
          misconception_code: "",
          misconception_tag_zh: "",
          bridge_zh: "",
          bridge_en: "",
          feedback_zh: "",
          feedback_en: "",
          grading_tier: "symbolic",
          next_step_index: stepCalls,
          session_completed: stepCalls >= 3,
          independent_pass: false,
          mastery_updated: false,
          mastery_tier: "practiced_assisted",
          verified_attempts_incremented: false,
          phase: "p4_l1_scaffold",
          rollback_target_phase: "",
          rollback_step_index: null,
          confidence: null,
          cbm_quadrant: "",
        };
      },
    );

    render(
      <StepScaffoldCard
        pathId="path_j_math"
        session={threeStepSession}
        onSubmitStep={onSubmitStep}
        onStartMode={onStartMode}
      />,
    );

    expect(screen.getByTestId("step-scaffold-progress")).toHaveTextContent(
      "Step 1 of 3",
    );
    fireEvent.change(screen.getByTestId("step-answer-input"), {
      target: { value: "4" },
    });
    fireEvent.click(screen.getByTestId("step-submit-btn"));
    await screen.findByTestId("step-active-panel-2");
    expect(screen.getByTestId("step-scaffold-progress")).toHaveTextContent(
      "Step 2 of 3",
    );

    fireEvent.change(screen.getByTestId("step-answer-input"), {
      target: { value: "2" },
    });
    fireEvent.click(screen.getByTestId("step-submit-btn"));
    await screen.findByTestId("step-active-panel-3");
    expect(screen.getByTestId("step-scaffold-progress")).toHaveTextContent(
      "Step 3 of 3",
    );

    fireEvent.change(screen.getByTestId("step-answer-input"), {
      target: { value: "2" },
    });
    fireEvent.click(screen.getByTestId("step-submit-btn"));
    expect(
      await screen.findByTestId("step-scaffold-completed-banner"),
    ).toBeInTheDocument();

    const startL2Btn = screen.getByTestId("step-start-l2-btn");
    expect(startL2Btn.className).toContain("min-h-[44px]");
    expect(screen.getByTestId("step-start-l0-btn")).toBeInTheDocument();
    fireEvent.click(startL2Btn);
    expect(onStartMode).toHaveBeenCalledWith("L2");
  });

  it("never collapses all steps when session_completed is false during p5_l2_transfer", async () => {
    const singleStep = makeL1Session({
      total_steps: 1,
      current_step_index: 0,
      steps: [makeL1Session().steps[0]],
    });
    const onSubmitStep = vi.fn(
      async (req: StepSubmitRequest): Promise<StepSubmitResponse> => ({
        session_id: req.session_id,
        step_id: req.step_id,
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
        grading_tier: "symbolic",
        next_step_index: 0,
        session_completed: false,
        independent_pass: false,
        mastery_updated: false,
        mastery_tier: "practiced_assisted",
        verified_attempts_incremented: false,
        phase: "p5_l2_transfer",
        rollback_target_phase: "",
        rollback_step_index: null,
        confidence: null,
        cbm_quadrant: "",
      }),
    );

    render(
      <StepScaffoldCard
        pathId="path_j_math"
        session={singleStep}
        onSubmitStep={onSubmitStep}
      />,
    );
    fireEvent.change(screen.getByTestId("step-answer-input"), {
      target: { value: "4" },
    });
    fireEvent.click(screen.getByTestId("step-submit-btn"));
    expect(await screen.findByTestId("step-l2-cbm")).toBeInTheDocument();
    expect(screen.getByTestId("step-active-panel-1")).toBeInTheDocument();
  });

  it("hides hints in L2 independent check, requires CBM certainty, and handles rollback", async () => {
    const l2Session = makeL1Session({
      mode: "L2",
      phase: "p5_l2_transfer",
      can_use_hints: false,
      cbm_required: true,
      unseen: true,
      current_step_index: 0,
      total_steps: 1,
      mastery_tier: "provisional_mastered",
      steps: [
        {
          ...makeL1Session().steps[0],
          max_hints: 0,
        },
      ],
    });

    const onSubmitStep = vi.fn(
      async (req: StepSubmitRequest): Promise<StepSubmitResponse> => ({
        session_id: req.session_id,
        step_id: req.step_id,
        step_index: 1,
        is_correct: false,
        sub_scaffold_correct: null,
        hint_level_used: 0,
        misconception_code: "jm_linear_sign_flip",
        misconception_tag_zh: "移项符号错误",
        bridge_zh: "请回到支架练习巩固移项变号。",
        bridge_en: "Let's review sign flipping in guided steps.",
        feedback_zh: "",
        feedback_en: "",
        grading_tier: "symbolic",
        next_step_index: 0,
        session_completed: false,
        independent_pass: false,
        mastery_updated: false,
        mastery_tier: "practiced_assisted",
        verified_attempts_incremented: false,
        phase: "p4_l1_scaffold",
        rollback_target_phase: "p4_l1_scaffold",
        rollback_step_index: 1,
        confidence: req.confidence ?? null,
        cbm_quadrant: "hypercorrection",
      }),
    );

    render(
      <StepScaffoldCard
        pathId="path_j_math"
        session={l2Session}
        onSubmitStep={onSubmitStep}
      />,
    );

    expect(screen.queryByTestId("step-hint-btn")).not.toBeInTheDocument();
    expect(screen.getByTestId("step-l2-cbm")).toBeInTheDocument();
    expect(screen.getByTestId("step-scaffold-unseen-badge")).toBeInTheDocument();

    fireEvent.change(screen.getByTestId("step-answer-input"), {
      target: { value: "10" },
    });
    // Submit blocked until certainty selected
    expect(screen.getByTestId("step-submit-btn")).toBeDisabled();

    fireEvent.keyDown(window, { key: "1", code: "Digit1", altKey: true });
    expect(screen.getByTestId("step-submit-btn")).not.toBeDisabled();

    fireEvent.click(screen.getByTestId("step-submit-btn"));
    await waitFor(() =>
      expect(onSubmitStep).toHaveBeenCalledWith(
        expect.objectContaining({ confidence: "certain", answer: "10" }),
      ),
    );
    expect(await screen.findByTestId("step-remediation-callout")).toHaveTextContent(
      "revisit the earlier step",
    );
    expect(screen.getByTestId("phase-dot-p4_l1_scaffold")).toHaveAttribute(
      "aria-current",
      "step",
    );
  });

  it("keeps CBM visible and hints hidden after L2 rollback on step 2, allows valid CBM retry, and offers L1 CTA", async () => {
    const base = makeL1Session();
    const l2TwoStepSession = makeL1Session({
      session_id: "sess_l2_rb_002",
      mode: "L2",
      phase: "p5_l2_transfer",
      can_use_hints: false,
      cbm_required: true,
      unseen: true,
      current_step_index: 1,
      total_steps: 2,
      completed_step_ids: ["s1"],
      mastery_tier: "provisional_mastered",
      steps: [
        {
          ...base.steps[0],
          completed: true,
          max_hints: 0,
        },
        {
          ...base.steps[1],
          completed: false,
          max_hints: 0,
        },
      ],
    });

    const onStartMode = vi.fn();
    const onSubmitStep = vi.fn(
      async (req: StepSubmitRequest): Promise<StepSubmitResponse> => {
        if (req.answer === "999") {
          return {
            session_id: req.session_id,
            step_id: req.step_id,
            step_index: 2,
            is_correct: false,
            sub_scaffold_correct: null,
            hint_level_used: 0,
            misconception_code: "jm_linear_sign_flip",
            misconception_tag_zh: "系数化为1出错",
            bridge_zh: "两边同除以系数 $2$ 时注意别漏除。",
            bridge_en: "Divide both sides by 2 carefully.",
            feedback_zh: "",
            feedback_en: "",
            grading_tier: "symbolic",
            next_step_index: 1,
            session_completed: false,
            independent_pass: false,
            mastery_updated: false,
            mastery_tier: "practiced_assisted",
            verified_attempts_incremented: false,
            phase: "p5_l2_transfer",
            rollback_target_phase: "p4_l1_scaffold",
            rollback_step_index: 2,
            confidence: req.confidence ?? null,
            cbm_quadrant: "uncertain_miss",
          };
        }
        return {
          session_id: req.session_id,
          step_id: req.step_id,
          step_index: 2,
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
          next_step_index: 2,
          session_completed: true,
          independent_pass: false,
          mastery_updated: true,
          mastery_tier: "practiced_assisted",
          verified_attempts_incremented: true,
          phase: "p5_l2_transfer",
          rollback_target_phase: "",
          rollback_step_index: null,
          confidence: req.confidence ?? null,
          cbm_quadrant: "calibrated_hit",
        };
      },
    );

    render(
      <StepScaffoldCard
        pathId="path_j_math"
        session={l2TwoStepSession}
        onSubmitStep={onSubmitStep}
        onStartMode={onStartMode}
      />,
    );

    expect(screen.getByTestId("step-completed-row-1")).toBeInTheDocument();
    expect(screen.getByTestId("step-active-panel-2")).toBeInTheDocument();

    // Wrong submission on step 2 triggers L2 procedural rollback to step 2
    fireEvent.change(screen.getByTestId("step-answer-input"), {
      target: { value: "999" },
    });
    fireEvent.click(screen.getByTestId("step-l2-cbm-unsure"));
    fireEvent.click(screen.getByTestId("step-submit-btn"));

    const callout = await screen.findByTestId("step-remediation-callout");
    const rollbackL1Btn = within(callout).getByTestId("step-rollback-l1-btn");
    expect(rollbackL1Btn).toBeVisible();
    expect(rollbackL1Btn.className).toContain("min-h-[44px]");

    // Must keep CBM bar visible and hints hidden on the active L2 session
    expect(screen.getByTestId("step-l2-cbm-certain")).toBeVisible();
    expect(screen.queryByTestId("step-hint-btn")).not.toBeInTheDocument();
    expect(screen.getByTestId("step-active-panel-2")).toBeInTheDocument();

    // Explicit rollback CTA launches a fresh L1 guided session
    fireEvent.click(rollbackL1Btn);
    expect(onStartMode).toHaveBeenCalledWith("L1");

    // Retrying step 2 on the active L2 session still requires and sends CBM confidence
    fireEvent.change(screen.getByTestId("step-answer-input"), {
      target: { value: "2" },
    });
    expect(screen.getByTestId("step-submit-btn")).toBeDisabled();
    fireEvent.click(screen.getByTestId("step-l2-cbm-certain"));
    expect(screen.getByTestId("step-submit-btn")).not.toBeDisabled();
    fireEvent.click(screen.getByTestId("step-submit-btn"));

    await waitFor(() =>
      expect(onSubmitStep).toHaveBeenNthCalledWith(
        2,
        expect.objectContaining({
          step_id: "s2",
          answer: "2",
          confidence: "certain",
        }),
      ),
    );
    expect(
      await screen.findByTestId("step-scaffold-completed-banner"),
    ).toBeInTheDocument();
  });
});
