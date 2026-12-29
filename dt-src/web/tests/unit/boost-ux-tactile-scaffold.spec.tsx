import fs from "node:fs";
import path from "node:path";
import React, { useRef, useState } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import appEn from "@/locales/en/app.json";
import appZh from "@/locales/zh/app.json";
import { AnchoredMenu } from "@/shared/ui/AnchoredMenu";
import {
  computeSafeFloatingPosition,
  rectsOverlap,
  toRectLike,
} from "@/shared/ui/floating-collision";
import { EmbeddedMathBlankScaffold } from "@/components/common/math/EmbeddedMathBlankScaffold";
import MathSymbolPalette from "@/components/common/math/MathSymbolPalette";
import {
  detectEmbeddedScaffoldFromStep,
  evaluateBlankScaffoldLocally,
  parseFormulaBlankTemplate,
  serializeBlankScaffoldAnswer,
  type EmbeddedMathBlankSpec,
  type MatrixBlankScaffoldSpec,
} from "@/lib/embedded-math-blank";
import { IntuitionHookMicroCard } from "@/components/learning/IntuitionHookMicroCard";
import { resolveIntuitionHookPreset } from "@/lib/p1-hook-presets";
import { resolveChoiceKeyIndex } from "@/lib/practice-keyboard";
import { setKeycapEchoEnabled } from "@/lib/feedback-experience";
import { OnboardingLaunchpad } from "@/components/chat/home/onboarding/OnboardingLaunchpad";
import { ChatWelcomeStage } from "@/features/chat/components/ChatWelcomeStage";
import { FastTrackPlacementModal } from "@/components/space/learning/FastTrackPlacementModal";
import { AdaptivePlacementDialog } from "@/features/pedagogy/components/AdaptivePlacementDialog";
import { StepScaffoldCard } from "@/components/space/learning/StepScaffoldCard";
import { PracticeTurn } from "@/components/learning/practice/session/PracticeTurn";
import * as stemAtlasApi from "@/features/pedagogy/transport/stem-atlas-api";
import type { StepScaffoldSessionResponse } from "@/lib/learning-api";
import type { PracticeQuestion } from "@/lib/practice-api";

const mocks = vi.hoisted(() => ({
  routerPush: vi.fn(),
  apiFetch: vi.fn(),
  apiRequest: vi.fn(),
  getPracticeQuestion: vi.fn(),
  checkPracticeAnswer: vi.fn(),
  savePracticeReview: vi.fn(),
  getPracticeReference: vi.fn(),
  listPracticeAppeals: vi.fn(),
  getPracticeHintState: vi.fn(),
  getPracticeHint: vi.fn(),
  listReadingLibraryMaterials: vi.fn(),
  generateMasteryPlacement: vi.fn(),
  submitMasteryPlacement: vi.fn(),
  installSamplePack: vi.fn(),
  getSamplePacksStatus: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.routerPush, replace: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/chat",
  useSearchParams: () => new URLSearchParams(""),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
  apiUrl: (p: string) => p,
}));

vi.mock("@/shared/api/typed-client", () => ({
  apiRequest: (...args: unknown[]) => mocks.apiRequest(...args),
}));

vi.mock("@/hooks/useModelSetupAccess", () => ({
  useModelSetupAccess: () => ({ owner: "single-user", admin: true }),
}));

vi.mock("@/components/access/CapabilityAccessContext", () => ({
  useCapabilityAccess: () => ({ refresh: vi.fn().mockResolvedValue(undefined) }),
}));

vi.mock("@/lib/beta-telemetry", () => ({
  recordBetaEvent: vi.fn().mockResolvedValue(undefined),
}));

vi.mock("@/lib/practice-export-api", () => ({
  installSamplePack: (...args: unknown[]) => mocks.installSamplePack(...args),
  getSamplePacksStatus: (...args: unknown[]) => mocks.getSamplePacksStatus(...args),
}));

vi.mock("@/lib/onboarding-api", () => ({
  fetchZeroKeyReadiness: vi.fn(async () => ({
    llm_configured: false,
    zero_key_ready: true,
    sample_packs: ["stem_math", "humanities_reading", "exam_cert"],
    local_ai: { detected: false, ready_for_one_click: false },
  })),
  activateHostedTrial: vi.fn(async () => ({ ok: true })),
}));

vi.mock("@/lib/reading-workspace-api", () => ({
  listReadingLibraryMaterials: (...args: unknown[]) =>
    mocks.listReadingLibraryMaterials(...args),
}));

vi.mock("@/lib/practice-api", async (orig) => {
  const actual = await orig<typeof import("@/lib/practice-api")>();
  return {
    ...actual,
    getPracticeQuestion: (...args: unknown[]) => mocks.getPracticeQuestion(...args),
    checkPracticeAnswer: (...args: unknown[]) => mocks.checkPracticeAnswer(...args),
    savePracticeReview: (...args: unknown[]) => mocks.savePracticeReview(...args),
    getPracticeReference: (...args: unknown[]) => mocks.getPracticeReference(...args),
    listPracticeAppeals: (...args: unknown[]) => mocks.listPracticeAppeals(...args),
    getPracticeHintState: (...args: unknown[]) => mocks.getPracticeHintState(...args),
    getPracticeHint: (...args: unknown[]) => mocks.getPracticeHint(...args),
  };
});

vi.mock("@/lib/closed-loop-api", async (orig) => {
  const actual = await orig<typeof import("@/lib/closed-loop-api")>();
  return {
    ...actual,
    generateMasteryPlacement: (...args: unknown[]) =>
      mocks.generateMasteryPlacement(...args),
    submitMasteryPlacement: (...args: unknown[]) =>
      mocks.submitMasteryPlacement(...args),
  };
});

vi.mock("@/lib/learning-api", async (orig) => {
  const actual = await orig<typeof import("@/lib/learning-api")>();
  return {
    ...actual,
    fetchOfflineKcPack: vi.fn().mockResolvedValue(null),
  };
});

vi.mock("@/features/pedagogy/transport/guidance-policy-api", async (orig) => {
  const actual =
    await orig<typeof import("@/features/pedagogy/transport/guidance-policy-api")>();
  return {
    ...actual,
    getGuidancePolicy: vi.fn().mockResolvedValue(null),
  };
});

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

// The question renders before HintPanel has restored its saved state.
function findReadyHintButton() {
  return waitFor(() => {
    const button = document.querySelector<HTMLButtonElement>('[data-hint-request="1"]');
    expect(button).toBeEnabled();
    return button!;
  });
}

function makePracticeQuestion(
  overrides?: Partial<PracticeQuestion["entry"]>,
): PracticeQuestion {
  return {
    entry: {
      id: 101,
      question: "Which matrix preserves Euclidean length?",
      question_type: "single_choice",
      options: {
        A: "Diagonal matrix",
        B: "Orthogonal matrix",
        C: "Nilpotent matrix",
        D: "Singular matrix",
      },
      ...overrides,
    },
    state: {
      version: 3,
      lapses: 0,
    },
  } as unknown as PracticeQuestion;
}

function makeStepSession(
  overrides: Partial<StepScaffoldSessionResponse> = {},
): StepScaffoldSessionResponse {
  return {
    session_id: "sess_boost_1",
    path_id: "path_u_linalg",
    problem_id: "prob_ortho",
    atlas_kc_id: "u_linalg.u06.ortho",
    subject_id: "u_linalg",
    unit_id: "u06",
    kc_name_zh: "正交对角化",
    mode: "L1",
    phase: "p1_hook",
    discipline_family: "math",
    mastery_tier: "unseen",
    stem_zh: "构造实对称矩阵 $A$ 的正交对角化 $D = P^T A P$。",
    stem_en: "Construct the orthogonal diagonalization $D = P^T A P$.",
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
        kc_id: "u_linalg.u06.ortho",
        prompt_zh: "选择矩阵特征值：\\det(A - \\lambda I) = ({{b1}} - \\lambda)({{b2}} - \\lambda)",
        prompt_en: "Fill eigenvalues: \\det(A - \\lambda I) = ({{b1}} - \\lambda)({{b2}} - \\lambda)",
        answer_type: "symbolic",
        options: {
          b1: "2|3|-1",
          b2: "5|0|-2",
        },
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
    ...overrides,
  };
}

beforeAll(() => {
  const i18n = initI18n("zh");
  i18n.addResourceBundle("en", "app", appEn, true, true);
  i18n.addResourceBundle("zh", "app", appZh, true, true);
});

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  sessionStorage.clear();
  setKeycapEchoEnabled(true);
  mocks.getSamplePacksStatus.mockResolvedValue({ installed: [], packs: [] });
  mocks.listReadingLibraryMaterials.mockResolvedValue({ materials: [] });
  mocks.listPracticeAppeals.mockResolvedValue([]);
  mocks.getPracticeHintState.mockResolvedValue({ hint_level_used: 0, hints: {} });
  mocks.getPracticeHint.mockResolvedValue({ level: 1, content: "Hint 1" });
  mocks.apiFetch.mockResolvedValue(
    new Response(JSON.stringify({ detected_any: false, runtimes: [] }), { status: 200 }),
  );
  mocks.apiRequest.mockResolvedValue({ detected_any: false, runtimes: [] });
});

afterEach(() => {
  cleanup();
});

describe("Boost UX, Tactile Controls, Placement, Anti-Collision & Embedded Math Scaffold", () => {
  it("1) renders Minimal Desk onboarding without fake wireframes, full-screen sample lesson, and clean Step 1 <-> Step 2 switch", async () => {
    render(<OnboardingLaunchpad onReady={vi.fn()} />);

    const screenRoot = screen.getByTestId("first-run-onboarding-screen");
    expect(screenRoot).toHaveAttribute("data-onboarding-step", "1");
    expect(screen.getByTestId("onboarding-minimal-desk")).toBeVisible();
    expect(screen.getByTestId("onboarding-intent-pdf")).toBeVisible();
    expect(screen.queryByTestId("onboarding-preview-pdf")).toBeNull();
    expect(screen.queryByTestId("onboarding-preview-sample")).toBeNull();
    expect(screen.queryByTestId("cognitive-band-onboarding-strip")).toBeNull();
    expect(screen.getByTestId("onboarding-connect-model-strip")).toBeVisible();

    // Entering the full-screen sample lesson stage reveals sample packs and opens interactive preview
    fireEvent.click(screen.getByTestId("onboarding-try-sample-btn"));
    expect(screen.getByTestId("onboarding-intent-sample")).toBeVisible();
    expect(screen.getByTestId("wizard-sample-teaser-stem")).toBeVisible();

    mocks.installSamplePack.mockResolvedValueOnce({
      pack_id: "stem_math",
      title: "概率直觉与贝叶斯推断",
      material_id: "mat_1",
      workspace_id: "ws_1",
      question_count: 3,
      read_href: "/learning/reading/ws_1?material=mat_1",
      practice_href: "/learning/practice",
    });
    fireEvent.click(screen.getByTestId("wizard-sample-install-stem"));
    expect(screen.queryByTestId("onboarding-intent-pdf")).toBeNull();
    expect(screen.getByTestId("wizard-sample-intuition-hook")).toBeVisible();
    const continueLink = await screen.findByTestId("wizard-sample-open-reader");
    expect(continueLink).toHaveAttribute("data-tactile", "commit");

    // Step 2: clicking Configure AI Model transitions cleanly to 2-choice model cards
    fireEvent.click(screen.getByTestId("wizard-tab-apikey"));
    expect(screen.getByTestId("first-run-onboarding-screen")).toHaveAttribute(
      "data-onboarding-step",
      "2",
    );
    expect(screen.getByTestId("onboarding-model-choice-grid")).toBeVisible();
    expect(screen.getByTestId("wizard-tab-apikey")).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("wizard-tab-local")).toHaveAttribute("aria-pressed", "false");

    // Returning to Step 1 restores the Minimal Desk
    fireEvent.click(screen.getByTestId("wizard-tab-sample"));
    expect(screen.getByTestId("first-run-onboarding-screen")).toHaveAttribute(
      "data-onboarding-step",
      "1",
    );
    expect(screen.getByTestId("onboarding-minimal-desk")).toBeVisible();
  });

  it("2) passes resolved data-side on AnchoredMenu, flips away from viewport/Submit collisions, and ships tactile CSS rules", () => {
    function MenuHarness({ anchorTop }: { anchorTop: number }) {
      const btnRef = useRef<HTMLButtonElement | null>(null);
      const [open, setOpen] = useState(true);
      return (
        <div>
          <button
            ref={(node) => {
              btnRef.current = node;
              if (node) {
                node.getBoundingClientRect = () =>
                  ({
                    left: 120,
                    top: anchorTop,
                    right: 220,
                    bottom: anchorTop + 32,
                    width: 100,
                    height: 32,
                    x: 120,
                    y: anchorTop,
                    toJSON: () => ({}),
                  }) as DOMRect;
              }
            }}
            type="button"
          >
            Trigger
          </button>
          {open ? (
            <AnchoredMenu
              anchor={btnRef}
              setOpen={setOpen}
              label="Study actions"
              testId="test-anchored-menu"
              side="top"
              align="start"
            >
              <button type="button">Action A</button>
            </AnchoredMenu>
          ) : null}
        </div>
      );
    }

    // Near top edge (anchorTop = 12) -> must flip from preferred "top" to "bottom"
    render(<MenuHarness anchorTop={12} />);
    const menu = screen.getByTestId("test-anchored-menu");
    expect(menu).toHaveAttribute("data-anchored-menu", "");
    expect(menu).toHaveAttribute("data-side", "bottom");
    expect(menu).toHaveAttribute("data-align", "start");
    cleanup();

    // Pure anti-collision geometry: must flip away from Submit button below anchor
    const anchor = toRectLike({ left: 100, top: 420, width: 180, height: 32 });
    const submitBtn = toRectLike({ left: 100, top: 468, width: 160, height: 44 });
    const placed = computeSafeFloatingPosition({
      anchor,
      panel: { width: 320, height: 220, minHeight: 140 },
      preferredSide: "bottom",
      align: "start",
      viewport: { width: 1024, height: 768 },
      avoidRects: [submitBtn],
    });
    const placedRect = toRectLike({
      left: placed.left,
      top: placed.top,
      width: 320,
      height: Math.min(220, placed.maxHeight),
    });
    expect(placed.side).toBe("top");
    expect(rectsOverlap(placedRect, submitBtn)).toBe(false);
    expect(rectsOverlap(placedRect, anchor)).toBe(false);

    // Selected-line protection near bottom edge: must flip above and never cover the line
    const bottomSelectedLine = toRectLike({ left: 200, top: 720, width: 120, height: 22 });
    const snipPlaced = computeSafeFloatingPosition({
      anchor: bottomSelectedLine,
      panel: { width: 300, height: 40, minHeight: 40 },
      preferredSide: "bottom",
      align: "center",
      viewport: { width: 1024, height: 768 },
      protectedAnchorRect: bottomSelectedLine,
    });
    const snipRect = toRectLike({
      left: snipPlaced.left,
      top: snipPlaced.top,
      width: 300,
      height: 40,
    });
    expect(snipPlaced.side).toBe("top");
    expect(rectsOverlap(snipRect, bottomSelectedLine)).toBe(false);

    // CSS contract: origin-aware AnchoredMenu animation & higher-specificity tactile commit rules + reduced motion
    const globalsCss = fs.readFileSync(path.join(process.cwd(), "app/globals.css"), "utf8");
    const liquidCss = fs.readFileSync(path.join(process.cwd(), "app/liquid-controls.css"), "utf8");
    expect(globalsCss).toContain("[data-anchored-menu][data-side]");
    expect(globalsCss).toContain("transform-origin: bottom center");
    expect(globalsCss).toContain('[data-snip-action-bar][data-side="left"]');
    expect(liquidCss).toContain('[data-tactile="commit"][data-tactile]');
    expect(liquidCss).toContain("translateY(-2px)");
    expect(liquidCss).toContain("prefers-reduced-motion: reduce");
    expect(menu.style.maxHeight).toMatch(/^\d+px$/);
  });

  it("3) enforces unified 1-4/A-D/Enter/H/Esc keyboard flow, <16ms optimistic feedback, and non-spoiler amber retry", async () => {
    expect(resolveChoiceKeyIndex("2", ["A", "B", "C", "D"])).toBe(1);
    expect(resolveChoiceKeyIndex("c", ["True", "False", "Maybe"])).toBe(2);
    expect(resolveChoiceKeyIndex("d", ["True", "False"])).toBe(-1);

    let resolveCheck!: (val: {
      correct: boolean;
      correct_answer: string;
      explanation: string;
    }) => void;
    mocks.getPracticeQuestion.mockResolvedValue(makePracticeQuestion());
    mocks.checkPracticeAnswer.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveCheck = resolve;
        }),
    );
    let resolveSave!: (val: { due_at: number; rating: "good"; correct: boolean }) => void;
    mocks.savePracticeReview.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveSave = resolve;
        }),
    );

    const onSaved = vi.fn();
    render(
      <PracticeTurn
        id={101}
        links={undefined}
        pocket={{
          open: false,
          setOpen: vi.fn(),
          setListening: vi.fn(),
          register: () => () => undefined,
        }}
        onSaved={onSaved}
        onSkip={vi.fn()}
        onBusy={vi.fn()}
      />,
    );

    await screen.findByText("Which matrix preserves Euclidean length?");
    await findReadyHintButton();

    // Press "1" -> selects option A + flashes keycap echo [data-key-pressed="true"]
    fireEvent.keyDown(window, { key: "1" });
    const choice0 = document.querySelector('[data-practice-choice-idx="0"]');
    expect(choice0).toHaveAttribute("data-key-pressed", "true");

    // IME composing Enter MUST NOT submit
    fireEvent.keyDown(window, { key: "Enter", isComposing: true });
    expect(mocks.checkPracticeAnswer).not.toHaveBeenCalled();

    // Pressing H dispatches progressive hint event
    const hintSpy = vi.fn();
    window.addEventListener("dt-practice-hint-hotkey", hintSpy);
    fireEvent.keyDown(window, { key: "h" });
    window.removeEventListener("dt-practice-hint-hotkey", hintSpy);
    expect(hintSpy).toHaveBeenCalledTimes(1);
    await waitFor(() => {
      expect(document.querySelector("[data-hint-panel]")).toHaveAttribute("data-hint-level", "1");
    });

    // Single-key Enter submits and synchronously shows <16ms optimistic checking status
    fireEvent.keyDown(window, { key: "Enter" });
    expect(mocks.checkPracticeAnswer).toHaveBeenCalledWith(101, "A", undefined);
    expect(screen.getByTestId("practice-optimistic-status")).toHaveAttribute(
      "data-optimistic-state",
      "checking",
    );

    // Resolve as WRONG -> amber non-spoiler state hides answer & offers Try again
    await act(async () => {
      resolveCheck({
        correct: false,
        correct_answer: "B",
        explanation: "Orthogonal matrices satisfy Q^T Q = I.",
      });
    });

    const verdictPanel = await screen.findByTestId("practice-verdict-panel");
    expect(verdictPanel).toHaveAttribute("data-verdict", "retry");
    expect(screen.queryByText("Orthogonal matrices satisfy Q^T Q = I.")).toBeNull();
    const tryAgainBtn = screen.getByTestId("practice-try-again-btn");
    expect(tryAgainBtn).toHaveAttribute("data-tactile", "commit");

    // Click Try again -> returns cleanly to draft mode, press "B" then Enter -> correct green state
    fireEvent.click(tryAgainBtn);
    mocks.checkPracticeAnswer.mockResolvedValueOnce({
      correct: true,
      correct_answer: "B",
      explanation: "Orthogonal matrices satisfy Q^T Q = I.",
    });
    fireEvent.keyDown(window, { key: "B" });
    fireEvent.keyDown(window, { key: "Enter" });

    await waitFor(() => {
      expect(screen.getByTestId("practice-verdict-panel")).toHaveAttribute(
        "data-verdict",
        "correct",
      );
    });
    expect(screen.getByTestId("practice-correct-progress-pill")).toBeVisible();

    // Press "4" (Easy) -> optimistic selection state renders immediately before save resolves
    fireEvent.keyDown(window, { key: "4" });
    expect(screen.getByTestId("objective-rate-easy")).toHaveAttribute(
      "data-optimistic-selected",
      "true",
    );
    await act(async () => {
      resolveSave({ due_at: 999999, rating: "good", correct: true });
    });
    expect(onSaved).toHaveBeenCalledTimes(1);
  });

  it("4) delivers untimed FastTrackPlacementModal with zero-confirm Skip, keyboard flow, and nonlinear progress leap", async () => {
    mocks.generateMasteryPlacement.mockResolvedValueOnce({
      token: "tok_leap_1",
      path_id: "path_linalg",
      topic_name: "线性代数",
      all_mastered: false,
      potential_exempted_total: 6,
      questions: [
        {
          item_id: "q_basic",
          kp_id: "kp_1",
          kp_name: "向量内积",
          module_name: "第一章",
          cascaded_count: 0,
          question: "正交向量的内积等于？",
          options: { A: "0", B: "1", C: "-1", D: "2" },
        },
        {
          item_id: "q_adv",
          kp_id: "kp_4",
          kp_name: "正交对角化",
          module_name: "第四章",
          cascaded_count: 3,
          question: "实对称矩阵必可正交对角化吗？",
          options: { A: "是", B: "否", C: "仅满秩时", D: "仅正定时" },
        },
      ],
    });
    mocks.submitMasteryPlacement.mockResolvedValueOnce({
      path_id: "path_linalg",
      total_tested: 2,
      exempted_count: 4,
      direct_passed_count: 1,
      cascaded_exempted_count: 3,
      exempted_objective_ids: ["kp_4", "kp_3", "kp_2", "kp_1"],
      remaining_weak_objectives: [],
      results: [
        {
          item_id: "q_basic",
          kp_id: "kp_1",
          kp_name: "向量内积",
          module_name: "第一章",
          passed: false,
          user_answer: "",
          correct_answer: "A",
          explanation: "正交向量内积为 0。",
        },
        {
          item_id: "q_adv",
          kp_id: "kp_4",
          kp_name: "正交对角化",
          module_name: "第四章",
          passed: true,
          user_answer: "A",
          correct_answer: "A",
          explanation: "谱定理保证实对称矩阵可正交对角化。",
          cascaded_names: ["特征值", "正交基", "对称矩阵"],
        },
      ],
      map: { counts: { mastered: 4, total: 4 }, modules: [] },
    });

    const onApplied = vi.fn();
    render(
      <FastTrackPlacementModal
        pathId="path_linalg"
        subjectName="线性代数"
        open
        onClose={vi.fn()}
        onApplied={onApplied}
      />,
    );

    await screen.findByTestId("placement-q_basic-A");
    const modal = screen.getByTestId("mastery-fast-track-modal");
    expect(modal).toHaveAttribute("data-untimed", "true");
    // No countdown timer anywhere
    expect(modal.textContent).not.toMatch(/\b\d{2}:\d{2}\b/);

    const skipBtn = screen.getByTestId("mastery-placement-skip-btn");
    const submitBtn = screen.getByTestId("mastery-placement-submit-btn");
    expect(skipBtn).toBeVisible();
    expect(submitBtn).toHaveAttribute("data-tactile", "commit");

    // Clicking Don't know / Skip marks Q1 skipped immediately (no confirm dialog)
    // and leaves browser focus on Skip button — pressing "1" then "Enter" must still submit Q2!
    // Q1 weight=1 out of totalWeight=5 -> 20%
    skipBtn.focus();
    fireEvent.click(skipBtn);
    expect(screen.getByTestId("placement-skipped-pill-q_basic")).toBeVisible();
    expect(screen.getByTestId("placement-nonlinear-progress")).toHaveAttribute(
      "data-progress-pct",
      "20",
    );

    // Press "1" on active Q2 while focus sits on Skip button -> transfers focus to Q2 choice & leaps 20% -> 100%
    fireEvent.keyDown(skipBtn, { key: "1" });
    const qAdvChoiceA = screen.getByTestId("placement-q_adv-A");
    expect(qAdvChoiceA).toHaveAttribute(
      "data-key-pressed",
      "true",
    );
    expect(document.activeElement).toBe(qAdvChoiceA);
    expect(screen.getByTestId("placement-nonlinear-progress")).toHaveAttribute(
      "data-progress-pct",
      "100",
    );
    expect(screen.getByTestId("placement-leap-notice")).toBeVisible();

    // Press Enter on the focused choice -> skipped Q1 sent as "", confirmed leap notice displays
    fireEvent.keyDown(document.activeElement ?? window, { key: "Enter" });
    await waitFor(() => expect(onApplied).toHaveBeenCalledTimes(1));
    expect(mocks.submitMasteryPlacement).toHaveBeenCalledWith(
      expect.objectContaining({
        answers: { q_basic: "", q_adv: "A" },
      }),
    );
    expect(screen.getByTestId("placement-leap-notice")).toHaveTextContent(
      "已跳过 3 个已掌握前置技能",
    );
  });

  it("5) supports keyboard-accessible embedded matrix/formula blank scaffolds and p1_hook 5s intuition micro-cards", () => {
    const matrixSpec: MatrixBlankScaffoldSpec = {
      kind: "matrix",
      bracket: "bmatrix",
      prefixLatex: "D = P^T A P =",
      rows: [
        [
          {
            type: "blank",
            slot: {
              id: "d11",
              expected: "5",
              options: [
                { value: "0", latex: "0" },
                { value: "5", latex: "5" },
                { value: "-1", latex: "-1" },
                { value: "half", latex: "\\frac{1}{2}" },
              ],
            },
          },
          { type: "fixed", latex: "0" },
        ],
        [
          { type: "fixed", latex: "0" },
          {
            type: "blank",
            slot: {
              id: "d22",
              expected: "2",
              options: [
                { value: "2", latex: "2" },
                { value: "5", latex: "5" },
              ],
            },
          },
        ],
      ],
    };

    function MatrixHarness() {
      const [vals, setVals] = useState<Record<string, string>>({});
      const evaluation = evaluateBlankScaffoldLocally(matrixSpec, vals);
      return (
        <div>
          <EmbeddedMathBlankScaffold
            spec={matrixSpec}
            values={vals}
            statuses={Object.keys(vals).length === 2 ? evaluation.statuses : undefined}
            onChange={setVals}
          />
          <output data-testid="serialized-matrix">
            {serializeBlankScaffoldAnswer(matrixSpec, vals)}
          </output>
        </div>
      );
    }

    render(<MatrixHarness />);
    expect(screen.getByTestId("embedded-math-blank-scaffold-progress")).toHaveTextContent(
      "0 / 2",
    );

    // Open blank d11 via ArrowDown and pick option 2 ("5") with key "2"
    const trigger1 = screen.getByTestId("math-blank-trigger-d11");
    fireEvent.keyDown(trigger1, { key: "ArrowDown" });
    expect(screen.getByTestId("math-blank-listbox-d11")).toBeVisible();
    const names = ["0", "5", "-1", "1/2"];
    names.forEach((name, index) => {
      const choice = screen.getByTestId("math-blank-option-d11-" + index);
      expect(choice).toHaveAccessibleName(name);
      expect(choice).toHaveAttribute("aria-label", name);
      expect(choice.querySelector(".katex")).not.toBeNull();
    });
    fireEvent.keyDown(trigger1, { key: "2" });
    expect(screen.queryByTestId("math-blank-listbox-d11")).toBeNull();

    // Open blank d22 via Enter and close via Esc, then pick option 1 ("2")
    const trigger2 = screen.getByTestId("math-blank-trigger-d22");
    fireEvent.keyDown(trigger2, { key: "Enter" });
    expect(screen.getByTestId("math-blank-listbox-d22")).toBeVisible();
    fireEvent.keyDown(trigger2, { key: "Escape" });
    expect(screen.queryByTestId("math-blank-listbox-d22")).toBeNull();
    fireEvent.click(trigger2);
    fireEvent.click(screen.getByTestId("math-blank-option-d22-0"));

    expect(screen.getByTestId("embedded-math-blank-scaffold-progress")).toHaveTextContent(
      "2 / 2",
    );
    expect(screen.getByTestId("serialized-matrix")).toHaveTextContent(
      "D = P^T A P = \\begin{bmatrix}5 & 0 \\\\ 0 & 2\\end{bmatrix}",
    );
    expect(trigger1).toHaveAttribute("data-blank-status", "correct");
    expect(trigger2).toHaveAttribute("data-blank-status", "correct");
    cleanup();

    // Formula template parser + StepScaffoldCard auto-detection + p1_hook 5s micro-interaction
    const formulaSpec = parseFormulaBlankTemplate("{{a}} + {{b}} = 7", {
      a: { options: [{ value: "3" }, { value: "4" }], expected: "3" },
      b: { options: [{ value: "4" }, { value: "5" }], expected: "4" },
    });
    expect(serializeBlankScaffoldAnswer(formulaSpec, { a: "3", b: "4" })).toBe("3 + 4 = 7");

    render(<StepScaffoldCard pathId="path_u_linalg" session={makeStepSession()} />);
    expect(screen.getByTestId("step-p1-hook-card")).toBeVisible();
    expect(screen.getByTestId("step-embedded-math-scaffold")).toBeVisible();
    expect(screen.getByTestId("step-submit-btn")).toBeDisabled();

    // Fill both embedded formula blanks in StepScaffoldCard -> unlocks submit CTA
    fireEvent.click(screen.getByTestId("math-blank-trigger-b1"));
    fireEvent.click(screen.getByTestId("math-blank-option-b1-0"));
    fireEvent.click(screen.getByTestId("math-blank-trigger-b2"));
    fireEvent.click(screen.getByTestId("math-blank-option-b2-0"));
    expect(screen.getByTestId("step-submit-btn")).toBeEnabled();
    cleanup();

    // Slider p1_hook (Harvard 0.1% Bayes) surprise vs match
    const bayesPreset = resolveIntuitionHookPreset({ samplePackId: "stem_math" });
    render(<IntuitionHookMicroCard preset={bayesPreset} />);
    fireEvent.change(screen.getByTestId("p1-hook-micro-card-slider"), {
      target: { value: "95" },
    });
    fireEvent.click(screen.getByTestId("p1-hook-micro-card-lock-btn"));
    expect(screen.getByTestId("p1-hook-micro-card")).toHaveAttribute(
      "data-hook-state",
      "surprise",
    );
    expect(screen.getByTestId("p1-hook-micro-card-comparison-bar")).toBeVisible();

    fireEvent.click(screen.getByTestId("p1-hook-micro-card-retry-btn"));
    fireEvent.change(screen.getByTestId("p1-hook-micro-card-slider"), {
      target: { value: "9" },
    });
    fireEvent.click(screen.getByTestId("p1-hook-micro-card-lock-btn"));
    expect(screen.getByTestId("p1-hook-micro-card")).toHaveAttribute(
      "data-hook-state",
      "matched",
    );
  });

  it("6) handles open-card Space flip, Esc sub-layer unwinding, and boundary edge cases", async () => {
    // Boundary inputs for helpers
    expect(resolveChoiceKeyIndex("", ["A", "B"])).toBe(-1);
    expect(resolveChoiceKeyIndex("1", [])).toBe(-1);
    expect(resolveChoiceKeyIndex("9", ["A", "B"])).toBe(-1);
    expect(resolveChoiceKeyIndex("e", ["A", "B", "C", "D"])).toBe(-1);

    const emptyFormula = parseFormulaBlankTemplate("x + y", {});
    expect(emptyFormula.segments).toHaveLength(1);
    expect(evaluateBlankScaffoldLocally(emptyFormula, {})).toEqual({
      canEvaluate: false,
      allCorrect: false,
      correctCount: 0,
      totalBlanks: 0,
      statuses: {},
    });

    // Zero-size/clamped viewport edge case never produces NaN or off-screen coordinates
    const clamped = computeSafeFloatingPosition({
      anchor: toRectLike({ left: 10, top: 10, width: 40, height: 20 }),
      panel: { width: 280, height: 120 },
      viewport: { width: 320, height: 200 },
      preferredSide: "top",
    });
    expect(Number.isFinite(clamped.left)).toBe(true);
    expect(Number.isFinite(clamped.top)).toBe(true);
    expect(clamped.left).toBeGreaterThanOrEqual(8);
    expect(clamped.top).toBeGreaterThanOrEqual(8);

    // Open-ended card: Space flips card, Esc closes open pocket layer without leaving page
    const setPocketOpen = vi.fn();
    mocks.getPracticeQuestion.mockResolvedValue(
      makePracticeQuestion({
        id: 202,
        question: "State the Rank-Nullity Theorem.",
        question_type: "short_answer",
        options: undefined,
      }),
    );
    mocks.checkPracticeAnswer.mockResolvedValueOnce({
      correct: null,
      correct_answer: "rank(A) + nullity(A) = n",
      explanation: "Dimension of column space plus kernel equals number of columns.",
    });

    const { rerender } = render(
      <PracticeTurn
        id={202}
        links={undefined}
        pocket={{
          open: true,
          setOpen: setPocketOpen,
          setListening: vi.fn(),
          register: () => () => undefined,
        }}
        onSaved={vi.fn()}
        onSkip={vi.fn()}
        onBusy={vi.fn()}
      />,
    );

    await screen.findByText("State the Rank-Nullity Theorem.");
    await findReadyHintButton();

    // Esc unwinds open pocket sub-layer cleanly
    fireEvent.keyDown(window, { key: "Escape" });
    expect(setPocketOpen).toHaveBeenCalledWith(false);

    // Re-render with pocket closed; Space flips open flashcard immediately
    rerender(
      <PracticeTurn
        id={202}
        links={undefined}
        pocket={{
          open: false,
          setOpen: setPocketOpen,
          setListening: vi.fn(),
          register: () => () => undefined,
        }}
        onSaved={vi.fn()}
        onSkip={vi.fn()}
        onBusy={vi.fn()}
      />,
    );

    // Inside textarea, Space must NOT flip card; Esc blurs textarea back to hotkey mode
    const textarea = screen.getByRole("textbox");
    textarea.focus();
    fireEvent.keyDown(textarea, { key: " ", code: "Space" });
    expect(mocks.checkPracticeAnswer).not.toHaveBeenCalled();

    fireEvent.keyDown(textarea, { key: "Escape" });
    expect(document.activeElement).not.toBe(textarea);

    // Outside textarea, Space flips open card
    fireEvent.keyDown(window, { key: " ", code: "Space" });
    await waitFor(() => {
      expect(mocks.checkPracticeAnswer).toHaveBeenCalledWith(202, "", undefined);
    });
    expect(await screen.findByTestId("practice-verdict-panel")).toHaveAttribute(
      "data-verdict",
      "pending",
    );
  });

  it("7) stays overflow-free and Submit-collision-free under compact Windows 125%/150% DPI viewports (1024x640)", async () => {
    // 1024x640 (Windows 150% DPI) with fractional rects & Submit sitting 150px below anchor
    const anchor = toRectLike({ left: 320.33, top: 130.67, width: 220.67, height: 36.33 });
    const submitBelow = toRectLike({ left: 340.5, top: 320.25, width: 180.5, height: 42.75 });
    const placed = computeSafeFloatingPosition({
      anchor,
      panel: { width: 280, height: 240, minHeight: 96 },
      preferredSide: "bottom",
      align: "start",
      viewport: { width: 1024, height: 640 },
      gap: 6,
      margin: 8,
      avoidRects: [submitBelow],
    });
    const placedRect = toRectLike({
      left: placed.left,
      top: placed.top,
      width: 280,
      height: Math.min(240, placed.maxHeight),
    });
    expect(rectsOverlap(placedRect, submitBelow)).toBe(false);
    expect(rectsOverlap(placedRect, anchor)).toBe(false);
    expect(placed.left).toBeGreaterThanOrEqual(8);
    expect(placed.top).toBeGreaterThanOrEqual(8);
    expect(placedRect.bottom).toBeLessThanOrEqual(632);

    // Tight vertical squeeze at 1024x640 where top has only 72px AND Submit sits right below anchor
    const tightAnchor = toRectLike({ left: 260.25, top: 82.5, width: 240, height: 36 });
    const submitImmediate = toRectLike({ left: 280, top: 132, width: 180, height: 44 });
    const nudged = computeSafeFloatingPosition({
      anchor: tightAnchor,
      panel: { width: 240, height: 200, minHeight: 96 },
      preferredSide: "bottom",
      align: "start",
      viewport: { width: 1024, height: 640 },
      gap: 6,
      margin: 8,
      avoidRects: [submitImmediate],
    });
    const nudgedRect = toRectLike({
      left: nudged.left,
      top: nudged.top,
      width: 240,
      height: Math.min(200, nudged.maxHeight),
    });
    expect(rectsOverlap(nudgedRect, submitImmediate)).toBe(false);
    expect(rectsOverlap(nudgedRect, tightAnchor)).toBe(false);

    // Compact layout guard on OnboardingLaunchpad Minimal Desk
    render(<OnboardingLaunchpad onReady={vi.fn()} />);
    expect(screen.getByTestId("onboarding-minimal-desk").className).toContain("min-w-0");
    expect(screen.getByTestId("onboarding-intent-pdf").className).toContain("min-w-0");
    cleanup();

    // Compact layout guard on FastTrackPlacementModal footer & equal-width Skip/Submit
    mocks.generateMasteryPlacement.mockResolvedValueOnce({
      token: "tok_dpi_1",
      path_id: "path_calc",
      topic_name: "微积分",
      all_mastered: false,
      potential_exempted_total: 2,
      questions: [
        {
          item_id: "q_dpi",
          kp_id: "kp_dpi",
          kp_name: "导数定义",
          module_name: "第一章",
          cascaded_count: 0,
          question: "$f(x)=x^2$ 的导数是？",
          options: { A: "$2x$", B: "$x$" },
        },
      ],
    });
    render(
      <FastTrackPlacementModal
        open
        pathId="path_calc"
        subjectName="微积分"
        onClose={vi.fn()}
        onApplied={vi.fn()}
      />,
    );
    await screen.findByTestId("placement-q_dpi-A");
    const footer = screen.getByTestId("mastery-placement-footer");
    expect(footer.className).toContain("shrink-0");
    expect(footer.className).toContain("sm:flex-nowrap");
    const actionPair = screen.getByTestId("mastery-placement-action-pair");
    expect(actionPair.className).toContain("grid-cols-2");
    expect(actionPair.className).toContain("items-stretch");
    const skipBtn = screen.getByTestId("mastery-placement-skip-btn");
    const submitBtn = screen.getByTestId("mastery-placement-submit-btn");
    expect(skipBtn.className).toContain("min-w-0");
    expect(submitBtn.className).toContain("min-w-0");
    expect(skipBtn.className).not.toContain("truncate");
    expect(submitBtn.className).not.toContain("truncate");
    expect(submitBtn).toHaveTextContent("提交摸底（0/1）");
    expect(submitBtn).toHaveAttribute("aria-label");
  });

  it("8) gracefully degrades incomplete or malformed weak-model blank scaffolds into plain inputs without crashing", () => {
    // 1) Partial weak-model step: slot b1 has choices, slot b2 is missing options -> b2 degrades to inline <input>
    const partialSpec = detectEmbeddedScaffoldFromStep({
      prompt_zh: "解得特征值 ({{b1}} - \\lambda)({{b2}} - \\lambda) = 0",
      options: {
        b1: "2|3|-1",
        b2: "",
      },
    });
    expect(partialSpec).not.toBeNull();

    const onPartialSubmit = vi.fn();
    function PartialHarness() {
      const [vals, setVals] = useState<Record<string, string>>({});
      return (
        <div>
          <EmbeddedMathBlankScaffold
            spec={partialSpec!}
            values={vals}
            onChange={setVals}
            onCompleteSubmit={onPartialSubmit}
          />
          <output data-testid="partial-serialized">
            {serializeBlankScaffoldAnswer(partialSpec!, vals)}
          </output>
        </div>
      );
    }

    render(<PartialHarness />);
    // b1 stays a combobox dropdown; b2 smoothly degrades to inline text input
    expect(screen.getByTestId("math-blank-trigger-b1")).toHaveAttribute("role", "combobox");
    const fallbackSlotInput = screen.getByTestId("math-blank-fallback-input-b2");
    expect(fallbackSlotInput.tagName).toBe("INPUT");
    expect(fallbackSlotInput).toHaveAttribute("data-blank-fallback", "input");

    fireEvent.click(screen.getByTestId("math-blank-trigger-b1"));
    fireEvent.click(screen.getByTestId("math-blank-option-b1-0"));
    fireEvent.change(fallbackSlotInput, { target: { value: "5" } });
    // IME composing Enter inside fallback input must NOT submit
    fireEvent.keyDown(fallbackSlotInput, { key: "Enter", isComposing: true });
    expect(onPartialSubmit).not.toHaveBeenCalled();

    expect(screen.getByTestId("embedded-math-blank-scaffold-progress")).toHaveTextContent("2 / 2");
    expect(screen.getByTestId("partial-serialized")).toHaveTextContent("2");
    expect(screen.getByTestId("partial-serialized")).toHaveTextContent("5");
    cleanup();

    // 2) Completely malformed weak-model matrix payload (empty rows / corrupted cells) -> plain full-width fallback input
    const brokenSpec = {
      kind: "matrix",
      prompt: "填写特征值矩阵",
      rows: [],
    } as unknown as EmbeddedMathBlankSpec;
    const onBrokenSubmit = vi.fn();
    function BrokenHarness() {
      const [vals, setVals] = useState<Record<string, string>>({});
      return (
        <EmbeddedMathBlankScaffold
          spec={brokenSpec}
          values={vals}
          onChange={setVals}
          onCompleteSubmit={onBrokenSubmit}
        />
      );
    }
    render(<BrokenHarness />);
    expect(screen.getByTestId("embedded-math-blank-scaffold")).toHaveAttribute(
      "data-scaffold-fallback",
      "input",
    );
    const fullFallbackInput = screen.getByTestId(
      "embedded-math-blank-scaffold-fallback-input",
    );
    fireEvent.change(fullFallbackInput, { target: { value: "diag(5, 2)" } });
    fireEvent.keyDown(fullFallbackInput, { key: "Enter" });
    expect(onBrokenSubmit).toHaveBeenCalledTimes(1);
    cleanup();

    // 3) StepScaffoldCard with corrupted weak-model embeddedScaffoldSpec unlocks Submit once fallback input is typed
    render(
      <StepScaffoldCard
        pathId="path_u_linalg"
        session={makeStepSession()}
        embeddedScaffoldSpec={brokenSpec}
      />,
    );
    expect(screen.getByTestId("step-embedded-math-scaffold")).toHaveAttribute(
      "data-scaffold-fallback",
      "input",
    );
    expect(screen.getByTestId("step-submit-btn")).toBeDisabled();
    fireEvent.change(screen.getByTestId("step-embedded-math-scaffold-fallback-input"), {
      target: { value: "diag(5, 2)" },
    });
    expect(screen.getByTestId("step-submit-btn")).toBeEnabled();
    cleanup();

    // 4) English locale preference in detectEmbeddedScaffoldFromStep preserves prose as `{ type: "text" }`
    const enSpec = detectEmbeddedScaffoldFromStep(
      {
        prompt_zh: "中文 {{a}} + {{b}}",
        prompt_en: "English {{a}} + {{b}}",
        options: { a: "1|2", b: "3|4" },
      },
      "en",
    );
    expect(enSpec?.kind).toBe("formula");
    expect(
      enSpec && enSpec.kind === "formula"
        ? enSpec.segments.some((s) => s.type === "text" && s.text.includes("English"))
        : false,
    ).toBe(true);
    expect(
      enSpec && enSpec.kind === "formula"
        ? enSpec.segments.some((s) => s.type === "math" && s.latex.includes("English"))
        : false,
    ).toBe(false);
  });

  it("9) fires onCompleteSubmit on keyboard-filling the last blank, closes dropdown on Tab, protects multi-select Space toggling, and gates hook kbd badges", async () => {
    const rafSpy = vi
      .spyOn(window, "requestAnimationFrame")
      .mockImplementation((cb: FrameRequestCallback) => {
        cb(0);
        return 1;
      });
    try {
      const twoBlankSpec = parseFormulaBlankTemplate("{{a}} + {{b}} = 7", {
        a: { options: [{ value: "3" }, { value: "4" }] },
        b: { options: [{ value: "4" }, { value: "5" }] },
      });
      const onCompleteSubmit = vi.fn();
      function TwoBlankHarness() {
        const [vals, setVals] = useState<Record<string, string>>({});
        return (
          <EmbeddedMathBlankScaffold
            spec={twoBlankSpec}
            values={vals}
            onChange={setVals}
            onCompleteSubmit={onCompleteSubmit}
          />
        );
      }

      render(<TwoBlankHarness />);
      const trigA = screen.getByTestId("math-blank-trigger-a");
      const trigB = screen.getByTestId("math-blank-trigger-b");

      // Open blank A, then press Tab -> dropdown must close cleanly instead of staying orphaned
      fireEvent.keyDown(trigA, { key: "Enter" });
      expect(screen.getByTestId("math-blank-listbox-a")).toBeVisible();
      fireEvent.keyDown(trigA, { key: "Tab" });
      expect(screen.queryByTestId("math-blank-listbox-a")).toBeNull();

      // Fill blank A via keyboard ("1") -> focuses blank B, does not submit yet
      fireEvent.keyDown(trigA, { key: "Enter" });
      fireEvent.keyDown(trigA, { key: "1" });
      expect(onCompleteSubmit).not.toHaveBeenCalled();

      // Fill final blank B via keyboard ("1") -> MUST invoke onCompleteSubmit with fresh closure
      fireEvent.keyDown(trigB, { key: "Enter" });
      fireEvent.keyDown(trigB, { key: "1" });
      expect(onCompleteSubmit).toHaveBeenCalledTimes(1);
      cleanup();

      // IntuitionHookMicroCard must NOT show misleading kbd hints when enableHotkeys is false
      const linalgHook = resolveIntuitionHookPreset({ subjectId: "u_linalg" });
      const { container: noHotkeyContainer } = render(
        <IntuitionHookMicroCard preset={linalgHook} enableHotkeys={false} />,
      );
      expect(noHotkeyContainer.querySelectorAll("kbd")).toHaveLength(0);
      cleanup();

      const { container: hotkeyContainer } = render(
        <IntuitionHookMicroCard preset={linalgHook} enableHotkeys />,
      );
      expect(hotkeyContainer.querySelectorAll("kbd").length).toBeGreaterThanOrEqual(3);
      cleanup();

      // Multi-choice PracticeTurn: Space on focused checkbox must NOT hijack toggling and submit prematurely
      const hintState = { hint_level_used: 0, hints: {} };
      let restoreHints!: (state: typeof hintState) => void;
      mocks.getPracticeHintState.mockReturnValueOnce(new Promise<typeof hintState>((resolve) => {
        restoreHints = resolve;
      }));
      mocks.getPracticeQuestion.mockResolvedValueOnce(
        makePracticeQuestion({
          id: 303,
          question: "Select all orthogonal transformations.",
          question_type: "multi_choice",
          options: { A: "Rotation", B: "Reflection", C: "Shear" },
        }),
      );
      render(
        <PracticeTurn
          id={303}
          links={undefined}
          pocket={{
            open: false,
            setOpen: vi.fn(),
            setListening: vi.fn(),
            register: () => () => undefined,
          }}
          onSaved={vi.fn()}
          onSkip={vi.fn()}
          onBusy={vi.fn()}
        />,
      );
      await screen.findByText("Select all orthogonal transformations.");
      expect(document.querySelector('[data-hint-request="1"]')).toBeNull();
      await act(async () => restoreHints(hintState));
      await findReadyHintButton();
      fireEvent.keyDown(window, { key: "1" }); // select A
      const checkboxes = screen.getAllByRole("checkbox");
      checkboxes[1].focus();
      fireEvent.keyDown(checkboxes[1], { key: " ", code: "Space" });
      expect(mocks.checkPracticeAnswer).not.toHaveBeenCalled();
    } finally {
      rafSpy.mockRestore();
    }
  });

  it("10) switches OnboardingLaunchpad reliably to Step 2 on every wizardReopenSignal increment after returning to Step 1 and closes open sample previews", async () => {
    mocks.installSamplePack.mockResolvedValue({
      pack_id: "stem_math",
      title: "概率直觉与贝叶斯推断",
      material_id: "mat_reopen",
      workspace_id: "ws_reopen",
      question_count: 3,
      read_href: "/learning/reading/ws_reopen?material=mat_reopen",
      practice_href: "/learning/practice",
    });

    // End-to-end through ChatWelcomeStage -> dynamic FirstRunModelWizard (OnboardingLaunchpad)
    const { rerender } = render(
      <ChatWelcomeStage needsModelSetup wizardReopenSignal={0} />,
    );

    const screenRoot = await screen.findByTestId("first-run-onboarding-screen");
    expect(screenRoot).toHaveAttribute("data-onboarding-step", "1");

    // Step 1 -> Step 2 -> Back to Step 1 (sets choice = "sample")
    fireEvent.click(screen.getByTestId("wizard-tab-apikey"));
    expect(screen.getByTestId("first-run-onboarding-screen")).toHaveAttribute(
      "data-onboarding-step",
      "2",
    );
    fireEvent.click(screen.getByTestId("wizard-tab-sample"));
    expect(screen.getByTestId("first-run-onboarding-screen")).toHaveAttribute(
      "data-onboarding-step",
      "1",
    );

    // Open sample preview on Step 1
    fireEvent.click(screen.getByTestId("onboarding-try-sample-btn"));
    fireEvent.click(screen.getByTestId("wizard-sample-install-stem"));
    expect(screen.getByTestId("wizard-sample-intuition-hook")).toBeVisible();

    // First model-requiring action increments wizardReopenSignal (0 -> 1) -> MUST jump to Step 2 and close sample preview
    rerender(<ChatWelcomeStage needsModelSetup wizardReopenSignal={1} />);
    expect(screen.getByTestId("first-run-onboarding-screen")).toHaveAttribute(
      "data-onboarding-step",
      "2",
    );
    expect(screen.getByTestId("onboarding-model-choice-grid")).toBeVisible();
    expect(screen.queryByTestId("wizard-sample-intuition-hook")).toBeNull();

    // Return to Step 1 again and verify sample preview stayed closed
    fireEvent.click(screen.getByTestId("wizard-tab-sample"));
    expect(screen.getByTestId("first-run-onboarding-screen")).toHaveAttribute(
      "data-onboarding-step",
      "1",
    );
    expect(screen.getByTestId("onboarding-intent-pdf")).toBeVisible();
    expect(screen.queryByTestId("onboarding-intent-sample")).toBeNull();

    // Open sample preview again, then trigger a SECOND wizardReopenSignal increment (1 -> 2)
    fireEvent.click(screen.getByTestId("onboarding-try-sample-btn"));
    fireEvent.click(screen.getByTestId("wizard-sample-install-stem"));
    expect(screen.getByTestId("wizard-sample-intuition-hook")).toBeVisible();
    rerender(<ChatWelcomeStage needsModelSetup wizardReopenSignal={2} />);
    expect(screen.getByTestId("first-run-onboarding-screen")).toHaveAttribute(
      "data-onboarding-step",
      "2",
    );
    expect(screen.getByTestId("onboarding-model-choice-grid")).toBeVisible();

    // Verify ChatWorkspace forwards wizardReopenSignal to ChatWelcomeStage
    const workspaceSrc = fs.readFileSync(
      path.join(process.cwd(), "features", "chat", "components", "ChatWorkspace.tsx"),
      "utf8",
    );
    expect(workspaceSrc).toContain("wizardReopenSignal={wizardReopenSignal}");
  });

  it("11) keeps AdaptivePlacementDialog Skip/Submit pinned with equal stretch height and marks stem-placement-done-btn tactile", async () => {
    const startSpy = vi
      .spyOn(stemAtlasApi, "startStemPlacement")
      .mockResolvedValueOnce({
        session_token: "tok_adapt_1",
        path_id: "path_linalg",
        subject_id: "u_linalg",
        completed: false,
        question_index: 1,
        min_questions: 10,
        max_questions: 15,
        current_item: {
          item_id: "item_a1",
          template_id: "tpl_a1",
          atlas_kc_id: "u_linalg.u01.t01",
          module_name: "线性变换",
          kc_name: "特征值与特征向量",
          question_type: "choice",
          prompt: "若 $A v = \\lambda v$ 且 $v \\neq 0$，则 $\\lambda$ 是？",
          options: { A: "特征值", B: "行列式", C: "矩阵的迹", D: "秩" },
        },
      });
    const answerSpy = vi
      .spyOn(stemAtlasApi, "answerStemPlacement")
      .mockResolvedValueOnce({
        session_token: "tok_adapt_1",
        completed: true,
        question_index: 2,
        min_questions: 10,
        max_questions: 15,
        consecutive_skips: 0,
        next_item: null,
      });
    const commitSpy = vi
      .spyOn(stemAtlasApi, "commitStemPlacement")
      .mockResolvedValueOnce({
        path_id: "path_linalg",
        subject_id: "u_linalg",
        placement_completed: true,
        exempted_count: 3,
        m0_prereqs: [],
      });

    try {
      render(
        <AdaptivePlacementDialog
          open
          pathId="path_linalg"
          subjectId="u_linalg"
          onClose={vi.fn()}
          onApplied={vi.fn()}
        />,
      );

      fireEvent.click(screen.getByTestId("stem-placement-start-btn"));
      const actionPair = await screen.findByTestId("stem-placement-action-pair");
      expect(actionPair.closest("footer")).not.toBeNull();
      expect(actionPair.className).toContain("grid-cols-2");
      expect(actionPair.className).toContain("items-stretch");

      const submitBtn = screen.getByTestId("stem-placement-submit-item-btn");
      expect(submitBtn).toHaveAttribute("data-tactile", "commit");

      fireEvent.click(screen.getByTestId("stem-placement-option-A"));
      fireEvent.click(submitBtn);

      const doneBtn = await screen.findByTestId("stem-placement-done-btn");
      expect(doneBtn.closest("footer")).not.toBeNull();
      expect(doneBtn).toHaveAttribute("data-tactile", "commit");
    } finally {
      startSpy.mockRestore();
      answerSpy.mockRestore();
      commitSpy.mockRestore();
    }
  });

  it("12) keeps MathSymbolPalette grid and footer unclipped under clamped 1024x640 compact maxHeight while avoiding Submit", () => {
    const origW = window.innerWidth;
    const origH = window.innerHeight;
    Object.defineProperty(window, "innerWidth", { configurable: true, value: 1024 });
    Object.defineProperty(window, "innerHeight", { configurable: true, value: 640 });

    function PaletteHarness() {
      const anchorRef = useRef<HTMLButtonElement | null>(null);
      return (
        <div>
          <button
            ref={(node) => {
              anchorRef.current = node;
              if (node) {
                node.getBoundingClientRect = () =>
                  ({
                    left: 320,
                    top: 365,
                    right: 380,
                    bottom: 397,
                    width: 60,
                    height: 32,
                    x: 320,
                    y: 365,
                    toJSON: () => ({}),
                  }) as DOMRect;
              }
            }}
            type="button"
          >
            Σ
          </button>
          <button
            type="button"
            data-testid="step-submit-btn"
            ref={(node) => {
              if (node) {
                node.getBoundingClientRect = () =>
                  ({
                    left: 320,
                    top: 412,
                    right: 480,
                    bottom: 456,
                    width: 160,
                    height: 44,
                    x: 320,
                    y: 412,
                    toJSON: () => ({}),
                  }) as DOMRect;
              }
            }}
          >
            Submit
          </button>
          <MathSymbolPalette
            anchorRef={anchorRef}
            placement="above"
            onInsert={vi.fn()}
            onInsertRawLatex={vi.fn()}
            onClose={vi.fn()}
          />
        </div>
      );
    }

    try {
      render(<PaletteHarness />);
      const dialog = document.querySelector<HTMLElement>('[data-math-symbol-palette="true"]');
      const body = document.querySelector<HTMLElement>('[data-math-palette-body="true"]');
      const grid = document.querySelector<HTMLElement>('[data-math-symbol-grid-scroll="true"]');
      const footer = document.querySelector<HTMLElement>('[data-math-palette-footer="true"]');
      expect(dialog).not.toBeNull();
      expect(body).not.toBeNull();
      expect(grid).not.toBeNull();
      expect(footer).not.toBeNull();

      // Anchor at top=365 with topMargin=58 and gap=8 clamps maxHeight to <= 299px above anchor
      expect(dialog?.getAttribute("data-side")).toBe("top");
      const maxH = Number.parseFloat(dialog?.style.maxHeight || "0");
      expect(maxH).toBeGreaterThanOrEqual(240);
      expect(maxH).toBeLessThanOrEqual(299);
      // Flex-column internal scroll structure must never impose an overflowing minHeight on the grid
      expect(body?.className).toContain("min-h-0");
      expect(body?.className).toContain("flex-1");
      expect(footer?.className).toContain("shrink-0");
      expect(grid?.style.minHeight || "").toBe("");
    } finally {
      Object.defineProperty(window, "innerWidth", { configurable: true, value: origW });
      Object.defineProperty(window, "innerHeight", { configurable: true, value: origH });
    }
  });

  it("13) preserves English/CJK prose as text segments, suppresses duplicate whitespace-padded {{ slotId }} prompts, and scrolls keyboard-navigated blank options", () => {
    // 1) English & CJK prose preserved as `{ type: "text" }`, math kept as `{ type: "math" }`, whitespace-padded slots parsed
    const parsedZh = parseFormulaBlankTemplate(
      "选择矩阵特征值：\\det(A - \\lambda I) = ({{ b1 }} - \\lambda)({{ b2 }} - \\lambda)",
      {
        b1: { options: [{ value: "2" }, { value: "3" }] },
        b2: { options: [{ value: "5" }, { value: "0" }] },
      },
    );
    expect(parsedZh.segments[0]).toEqual({ type: "text", text: "选择矩阵特征值：" });
    expect(parsedZh.segments[1]).toEqual({
      type: "math",
      latex: "\\det(A - \\lambda I) = (",
    });
    expect(parsedZh.segments[2]?.type).toBe("blank");

    const parsedEn = parseFormulaBlankTemplate(
      "Fill in the blanks: {{ a }} and {{ b }} are eigenvalues.",
      {
        a: { options: [{ value: "1" }, { value: "2" }] },
        b: { options: [{ value: "3" }, { value: "4" }] },
      },
    );
    expect(parsedEn.segments).toEqual([
      { type: "text", text: "Fill in the blanks:" },
      expect.objectContaining({ type: "blank" }),
      { type: "text", text: "and" },
      expect.objectContaining({ type: "blank" }),
      { type: "text", text: "are eigenvalues." },
    ]);

    const parsedCjkNoColon = parseFormulaBlankTemplate(
      "解得特征值 ({{ b1 }} - \\lambda)({{ b2 }} - \\lambda) = 0",
      {
        b1: { options: [{ value: "2" }, { value: "3" }] },
        b2: { options: [{ value: "5" }, { value: "0" }] },
      },
    );
    expect(parsedCjkNoColon.segments[0]).toEqual({ type: "text", text: "解得特征值" });
    expect(parsedCjkNoColon.segments[1]).toEqual({ type: "math", latex: "(" });

    // 2) StepScaffoldCard must NOT render duplicate raw `{{ b1 }}` prompt above EmbeddedMathBlankScaffold
    const paddedSession = makeStepSession({
      steps: [
        {
          ...makeStepSession().steps[0],
          prompt_zh: "选择矩阵特征值：\\det(A - \\lambda I) = ({{ b1 }} - \\lambda)({{ b2 }} - \\lambda)",
          prompt_en: "Fill eigenvalues: \\det(A - \\lambda I) = ({{ b1 }} - \\lambda)({{ b2 }} - \\lambda)",
        },
      ],
    });
    render(<StepScaffoldCard pathId="path_u_linalg" session={paddedSession} />);
    const activePanel = screen.getByTestId("step-active-panel-1");
    expect(activePanel.textContent).not.toContain("{{ b1 }}");
    expect(activePanel.textContent).not.toContain("{{ b2 }}");
    expect(screen.getByTestId("step-embedded-math-scaffold")).toBeVisible();
    cleanup();

    // 3) Keyboard ArrowDown/ArrowUp in EmbeddedMathBlankScaffold calls scrollIntoView({ block: "nearest" })
    const scrollIntoViewSpy = vi.fn();
    const origScrollIntoView = Element.prototype.scrollIntoView;
    Element.prototype.scrollIntoView = scrollIntoViewSpy;
    try {
      const longSpec = parseFormulaBlankTemplate("x = {{ s1 }}", {
        s1: {
          options: Array.from({ length: 8 }, (_, idx) => ({
            value: String(idx + 1),
            latex: String(idx + 1),
          })),
        },
      });
      render(
        <EmbeddedMathBlankScaffold
          spec={longSpec}
          values={{}}
          onChange={vi.fn()}
        />,
      );
      const trigger = screen.getByTestId("math-blank-trigger-s1");
      fireEvent.keyDown(trigger, { key: "ArrowDown" });
      scrollIntoViewSpy.mockClear();
      fireEvent.keyDown(trigger, { key: "ArrowDown" });
      expect(scrollIntoViewSpy).toHaveBeenCalledWith({ block: "nearest" });
      expect(trigger).toHaveAttribute("aria-activedescendant");
    } finally {
      Element.prototype.scrollIntoView = origScrollIntoView;
    }
  });

  it("14) prevents async listReadingLibraryMaterials from switching to apikey and unmounting an active sample preview", async () => {
    let resolveLibrary!: (val: {
      materials: Array<{ material_id: string; render_mode: string }>;
    }) => void;
    mocks.listReadingLibraryMaterials.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveLibrary = resolve;
        }),
    );
    mocks.installSamplePack.mockResolvedValueOnce({
      pack_id: "stem_math",
      title: "概率直觉与贝叶斯推断",
      material_id: "mat_sample_1",
      workspace_id: "ws_1",
      question_count: 3,
      read_href: "/learning/reading/ws_1?material=mat_sample_1",
      practice_href: "/learning/practice",
    });

    render(<OnboardingLaunchpad onReady={vi.fn()} />);
    expect(screen.getByTestId("first-run-onboarding-screen")).toHaveAttribute(
      "data-onboarding-step",
      "1",
    );

    // User immediately enters sample preview BEFORE listReadingLibraryMaterials resolves
    fireEvent.click(screen.getByTestId("onboarding-try-sample-btn"));
    fireEvent.click(screen.getByTestId("wizard-sample-install-stem"));
    expect(screen.getByTestId("wizard-sample-intuition-hook")).toBeVisible();

    // Now async library fetch resolves reporting a user-owned PDF -> MUST NOT jump to Step 2 or unmount preview!
    await act(async () => {
      resolveLibrary({
        materials: [{ material_id: "user_own_pdf_1", render_mode: "pdf" }],
      });
    });

    expect(screen.getByTestId("first-run-onboarding-screen")).toHaveAttribute(
      "data-onboarding-step",
      "1",
    );
    expect(screen.getByTestId("wizard-sample-intuition-hook")).toBeVisible();
    expect(screen.queryByTestId("onboarding-model-choice-grid")).toBeNull();
  });

  it("15) hands off keyboard focus from Hint button on 1-4/A-D so Enter submits instead of re-triggering Hint, and preserves placement scrollTop=0 on initial open", async () => {
    // 1) PracticeTurn: focus on Hint button -> press "2" -> press Enter -> submits "B", NEVER triggers Hint!
    mocks.getPracticeQuestion.mockResolvedValueOnce(makePracticeQuestion());
    mocks.checkPracticeAnswer.mockResolvedValueOnce({
      correct: true,
      correct_answer: "B",
      explanation: "Orthogonal matrices satisfy Q^T Q = I.",
    });

    render(
      <PracticeTurn
        id={101}
        links={undefined}
        pocket={{
          open: false,
          setOpen: vi.fn(),
          setListening: vi.fn(),
          register: () => () => undefined,
        }}
        onSaved={vi.fn()}
        onSkip={vi.fn()}
        onBusy={vi.fn()}
      />,
    );

    await screen.findByText("Which matrix preserves Euclidean length?");
    const hintBtn = await findReadyHintButton();
    hintBtn.focus();
    expect(document.activeElement).toBe(hintBtn);

    fireEvent.keyDown(hintBtn, { key: "2" });
    expect(document.activeElement).not.toBe(hintBtn);

    fireEvent.keyDown(document.activeElement ?? window, { key: "Enter" });
    expect(mocks.checkPracticeAnswer).toHaveBeenCalledWith(101, "B", undefined);
    expect(mocks.getPracticeHint).not.toHaveBeenCalled();
    cleanup();

    // 2) StepScaffoldCard choice step: focus on step-hint-btn -> press "1" -> press Enter -> submits choice A
    const onSubmitStep = vi.fn().mockResolvedValue({
      is_correct: true,
      phase: "p2_build",
      mastery_tier: "practiced_assisted",
      next_step_index: 1,
      session_completed: true,
      independent_pass: false,
      hint_level_used: 0,
    });
    const onRequestHint = vi.fn();
    const choiceStepSession = makeStepSession({
      steps: [
        {
          ...makeStepSession().steps[0],
          prompt_zh: "正交矩阵满足哪条性质？",
          answer_type: "choice",
          options: { A: "$Q^T Q = I$", B: "$Q^2 = 0$" },
        },
      ],
    });
    render(
      <StepScaffoldCard
        pathId="path_u_linalg"
        session={choiceStepSession}
        onSubmitStep={onSubmitStep}
        onRequestHint={onRequestHint}
      />,
    );
    const stepHintBtn = screen.getByTestId("step-hint-btn");
    stepHintBtn.focus();
    expect(document.activeElement).toBe(stepHintBtn);

    fireEvent.keyDown(stepHintBtn, { key: "1" });
    expect(document.activeElement).not.toBe(stepHintBtn);

    fireEvent.keyDown(document.activeElement ?? window, { key: "Enter" });
    await waitFor(() => expect(onSubmitStep).toHaveBeenCalledTimes(1));
    expect(onRequestHint).not.toHaveBeenCalled();
    cleanup();

    // 3) FastTrackPlacementModal: initial open preserves scrollTop=0 (no scrollIntoView on Q1), only scrolls on Q2 advance
    const scrollSpy = vi.fn();
    const origScroll = Element.prototype.scrollIntoView;
    Element.prototype.scrollIntoView = scrollSpy;
    try {
      mocks.generateMasteryPlacement.mockResolvedValueOnce({
        token: "tok_scroll_1",
        path_id: "path_linalg",
        topic_name: "线性代数",
        all_mastered: false,
        potential_exempted_total: 2,
        questions: [
          {
            item_id: "q_first",
            kp_id: "kp_1",
            kp_name: "内积",
            module_name: "第一章",
            cascaded_count: 0,
            question: "Q1?",
            options: { A: "0", B: "1" },
          },
          {
            item_id: "q_second",
            kp_id: "kp_2",
            kp_name: "正交",
            module_name: "第二章",
            cascaded_count: 0,
            question: "Q2?",
            options: { A: "是", B: "否" },
          },
        ],
      });
      render(
        <FastTrackPlacementModal
          open
          pathId="path_linalg"
          subjectName="线性代数"
          onClose={vi.fn()}
          onApplied={vi.fn()}
        />,
      );
      await screen.findByTestId("placement-q_first-A");
      // Reassurance banner stays visible at scrollTop = 0; Q1 must NOT trigger scrollIntoView on initial open
      expect(scrollSpy).not.toHaveBeenCalled();

      // Selecting Q1 advances to Q2 -> now scrollIntoView fires for Q2
      fireEvent.click(screen.getByTestId("placement-q_first-A"));
      expect(scrollSpy).toHaveBeenCalledTimes(1);
    } finally {
      Element.prototype.scrollIntoView = origScroll;
    }
  });

  it("16) parses blanks inside $...$/$$...$$/\\(...\\) without stray delimiters and preserves LaTeX commands/chemistry/scripts as math", () => {
    const slots = {
      b1: { options: [{ value: "2" }, { value: "3" }] },
      b2: { options: [{ value: "5" }, { value: "0" }] },
    };

    // Blanks enclosed inside $...$ and $$...$$ must never leak stray literal `$`
    const enclosedInline = parseFormulaBlankTemplate(
      "Find $\\det(A - {{ b1 }} I) = {{ b2 }}$ now.",
      slots,
    );
    expect(enclosedInline.segments).toEqual([
      { type: "text", text: "Find" },
      { type: "math", latex: "\\det(A -" },
      expect.objectContaining({ type: "blank" }),
      { type: "math", latex: "I) =" },
      expect.objectContaining({ type: "blank" }),
      { type: "text", text: "now." },
    ]);

    const enclosedBlock = parseFormulaBlankTemplate(
      "$$D = P^T A P = {{b1}} + {{b2}}$$",
      slots,
    );
    expect(enclosedBlock.segments).toEqual([
      { type: "math", latex: "D = P^T A P =" },
      expect.objectContaining({ type: "blank" }),
      { type: "math", latex: "+" },
      expect.objectContaining({ type: "blank" }),
    ]);

    // LaTeX commands with multi-letter arguments, chemistry, environments & scripts stay `{ type: "math" }`
    const fracAndBold = parseFormulaBlankTemplate(
      "Find \\frac{ab}{cd} + \\mathbf{Ax} = {{b1}} and {{b2}}",
      slots,
    );
    expect(fracAndBold.segments[0]).toEqual({ type: "text", text: "Find" });
    expect(fracAndBold.segments[1]).toEqual({
      type: "math",
      latex: "\\frac{ab}{cd} + \\mathbf{Ax} =",
    });
    expect(fracAndBold.segments[3]).toEqual({ type: "text", text: "and" });

    const chemSpec = parseFormulaBlankTemplate(
      "\\ce{H2O} + \\ce{CO2} \\to {{b1}} + {{b2}}",
      slots,
    );
    expect(chemSpec.segments[0]).toEqual({
      type: "math",
      latex: "\\ce{H2O} + \\ce{CO2} \\to",
    });

    const matrixEnvAndScript = parseFormulaBlankTemplate(
      "Compute A^T A = {{b1}} and F_{net} = {{b2}}",
      slots,
    );
    expect(matrixEnvAndScript.segments[0]).toEqual({ type: "text", text: "Compute" });
    expect(matrixEnvAndScript.segments[1]).toEqual({ type: "math", latex: "A^T A =" });
    expect(matrixEnvAndScript.segments[3]).toEqual({ type: "text", text: "and" });
    expect(matrixEnvAndScript.segments[4]).toEqual({ type: "math", latex: "F_{net} =" });

    // Upright units & plain prose without LaTeX remain `{ type: "text" }`
    const unitSpec = parseFormulaBlankTemplate("Concentration: {{b1}} mol/L + {{b2}}", slots);
    expect(unitSpec.segments[0]).toEqual({ type: "text", text: "Concentration:" });
    expect(unitSpec.segments[2]).toEqual({ type: "text", text: "mol/L +" });
  });

  it("17) does not hijack Space on CbmConfidenceBar radio buttons for open/written PracticeTurn cards", async () => {
    const writtenQuestion: PracticeQuestion = {
      ...makePracticeQuestion(),
      entry: {
        ...makePracticeQuestion().entry,
        question_type: "short_answer",
        question: "State the defining property of an orthogonal matrix.",
        options: {},
      },
    };
    mocks.getPracticeQuestion.mockResolvedValueOnce(writtenQuestion);
    mocks.checkPracticeAnswer.mockResolvedValueOnce({
      correct: null,
      correct_answer: "Q^T Q = I",
      explanation: "Columns are orthonormal.",
    });

    render(
      <PracticeTurn
        id={202}
        links={undefined}
        pocket={{
          open: false,
          setOpen: vi.fn(),
          setListening: vi.fn(),
          register: () => () => undefined,
        }}
        onSaved={vi.fn()}
        onSkip={vi.fn()}
        onBusy={vi.fn()}
      />,
    );

    await screen.findByText("State the defining property of an orthogonal matrix.");
    await findReadyHintButton();
    const textarea = screen.getByRole("textbox");
    fireEvent.change(textarea, { target: { value: "Q^T Q = I" } });

    const certainRadio = await screen.findByTestId("practice-cbm-confidence-certain");
    certainRadio.focus();
    expect(document.activeElement).toBe(certainRadio);

    // Pressing Space on the role="radio" confidence button must NOT submit/flip the card
    const spaceEv = new KeyboardEvent("keydown", {
      key: " ",
      code: "Space",
      bubbles: true,
      cancelable: true,
    });
    certainRadio.dispatchEvent(spaceEv);
    expect(spaceEv.defaultPrevented).toBe(false);
    expect(mocks.checkPracticeAnswer).not.toHaveBeenCalled();

    // Pressing Space outside radio controls still flips/checks open cards cleanly
    certainRadio.blur();
    fireEvent.keyDown(document.body, { key: " ", code: "Space" });
    await waitFor(() => expect(mocks.checkPracticeAnswer).toHaveBeenCalledTimes(1));
  });

  it("18) enforces floating-collision compact/lateral Submit clearance, closes EmbeddedMathBlankScaffold on disabled + Home/End keys, and avoids snap-mandatory hiding recentStrip in MathSymbolPalette", () => {
    // 1) Compact anchor clearance when availH < minHeight and Submit blocks below
    const compactAnchor = toRectLike({ left: 320, top: 200, width: 60, height: 32 });
    const submitBelow = toRectLike({ left: 300, top: 248, width: 180, height: 44 });
    const placedCompact = computeSafeFloatingPosition({
      anchor: compactAnchor,
      panel: { width: 448, height: 620, minHeight: 240 },
      preferredSide: "top",
      align: "start",
      viewport: { width: 1024, height: 640 },
      gap: 8,
      margin: 12,
      topMargin: 58,
      bottomMargin: 12,
      avoidRects: [submitBelow],
    });
    const placedRect = toRectLike({
      left: placedCompact.left,
      top: placedCompact.top,
      width: 448,
      height: Math.min(620, placedCompact.maxHeight),
    });
    expect(rectsOverlap(placedRect, submitBelow)).toBe(false);
    expect(rectsOverlap(placedRect, compactAnchor)).toBe(false);

    // 2) Lateral placement avoids bottom-right Submit button
    const leftAnchor = toRectLike({ left: 100, top: 380, width: 80, height: 32 });
    const bottomRightSubmit = toRectLike({ left: 200, top: 560, width: 180, height: 44 });
    const placedLateral = computeSafeFloatingPosition({
      anchor: leftAnchor,
      panel: { width: 220, height: 300, minHeight: 120 },
      preferredSide: "right",
      align: "start",
      viewport: { width: 1024, height: 640 },
      gap: 8,
      margin: 8,
      avoidRects: [bottomRightSubmit],
    });
    const lateralRect = toRectLike({
      left: placedLateral.left,
      top: placedLateral.top,
      width: 220,
      height: Math.min(300, placedLateral.maxHeight),
    });
    expect(rectsOverlap(lateralRect, bottomRightSubmit)).toBe(false);

    // 3) EmbeddedMathBlankScaffold supports Home/End and immediately closes listbox when disabled flips true
    const spec = parseFormulaBlankTemplate("x = {{ s1 }}", {
      s1: {
        options: [
          { value: "1", latex: "1" },
          { value: "2", latex: "2" },
          { value: "3", latex: "3" },
        ],
      },
    });
    const { rerender } = render(
      <EmbeddedMathBlankScaffold spec={spec} values={{}} onChange={vi.fn()} />,
    );
    const trigger = screen.getByTestId("math-blank-trigger-s1");
    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    expect(screen.getByTestId("math-blank-listbox-s1")).toBeVisible();
    fireEvent.keyDown(trigger, { key: "End" });
    expect(trigger.getAttribute("aria-activedescendant")).toMatch(/-opt-2$/);
    fireEvent.keyDown(trigger, { key: "Home" });
    expect(trigger.getAttribute("aria-activedescendant")).toMatch(/-opt-0$/);

    rerender(<EmbeddedMathBlankScaffold spec={spec} values={{}} onChange={vi.fn()} disabled />);
    expect(screen.queryByTestId("math-blank-listbox-s1")).toBeNull();
    cleanup();

    // 4) MathSymbolPalette compact height disables snap-mandatory on grid scroll so recentStrip is never auto-scrolled out of view
    const origW = window.innerWidth;
    const origH = window.innerHeight;
    Object.defineProperty(window, "innerWidth", { configurable: true, value: 1024 });
    Object.defineProperty(window, "innerHeight", { configurable: true, value: 640 });
    function CompactPaletteHarness() {
      const anchorRef = useRef<HTMLButtonElement | null>(null);
      return (
        <div>
          <button
            ref={(node) => {
              anchorRef.current = node;
              if (node) {
                node.getBoundingClientRect = () =>
                  ({
                    left: 160,
                    top: 360,
                    right: 200,
                    bottom: 392,
                    width: 40,
                    height: 32,
                    x: 160,
                    y: 360,
                    toJSON: () => ({}),
                  }) as DOMRect;
              }
            }}
            type="button"
          >
            Σ
          </button>
          <MathSymbolPalette
            anchorRef={anchorRef}
            placement="above"
            onInsert={vi.fn()}
            onInsertRawLatex={vi.fn()}
            onClose={vi.fn()}
          />
        </div>
      );
    }
    try {
      render(<CompactPaletteHarness />);
      const grid = document.querySelector<HTMLElement>('[data-math-symbol-grid-scroll="true"]');
      expect(grid).not.toBeNull();
      expect(grid?.className ?? "").not.toContain("snap-mandatory");
    } finally {
      Object.defineProperty(window, "innerWidth", { configurable: true, value: origW });
      Object.defineProperty(window, "innerHeight", { configurable: true, value: origH });
    }
  });
});
