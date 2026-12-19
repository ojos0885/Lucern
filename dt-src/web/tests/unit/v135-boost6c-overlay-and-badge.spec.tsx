import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import {
  DeterministicVerificationBadge,
  TEN_SUBJECT_VERIFIER_META,
  type StemSubjectId,
  type VerificationSurface,
} from "@/shared/ui/DeterministicVerificationBadge";
import {
  LectureQuickCheckOverlay,
  type LectureClosureResult,
} from "@/features/whiteboard/components/LectureQuickCheckOverlay";
import {
  NumericCurvePreviewCard,
  type NumericCurveApiResponse,
} from "@/features/whiteboard/components/NumericCurvePreviewCard";
import type { WhiteboardQuickCheckSpec } from "@/features/whiteboard/transport/whiteboard-api";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: { defaultValue?: string }) => opts?.defaultValue ?? key,
    i18n: { language: "zh" },
  }),
}));

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const SAMPLE_QUICK_CHECK: WhiteboardQuickCheckSpec = {
  check_id: "qc_inflection_1",
  kc_id: "u_calc.u03.t11.s2",
  question_zh: "已知 $f(x) = x^3 - 3x$，在 $x = 1$ 处导数 $f'(1)$ 等于多少？",
  expected_answer_canonical: "0",
  accepted_variants: ["0", "f'(1)=0"],
  praise_zh: "准确！x = 1 是 f(x) 的驻点且为极小值点。",
  gentle_nudge_zh: "先对 x^3 - 3x 求导得 3x^2 - 3，再代入 x = 1。",
  anchor_frame_id: "frame_02",
  anchor_block_id: "block_01",
};

const SAMPLE_CURVE_RESPONSE: NumericCurveApiResponse = {
  kind: "function_micro_element",
  title_zh: "x**3 - 3*x 数值曲线",
  x_range: [-3, 3],
  y_range: [-5, 5],
  curves: [
    {
      id: "c1",
      label: "x**3 - 3*x",
      tone: "focal",
      points: [
        [-2, -2],
        [-1, 2],
        [0, 0],
        [1, -2],
        [2, 2],
      ],
    },
  ],
  shaded_area: {
    curve_id: "c1",
    x0: 0,
    x1: 2,
    label: "∫ = -2",
  },
  annotations: [
    { x: -1, y: 2, text: "极大 (-1, 2)" },
    { x: 1, y: -2, text: "极小 (1, -2)" },
    { x: 0, y: 0, text: "零点 (0, 0)" },
  ],
  verification_meta: {
    elapsed_ms: 842,
    sympy_verified: true,
    engine_type: "sympy_symbolic",
    sandbox_mode: "builtin_pure_math_subprocess",
    sample_count: 180,
    exact_landmarks: {
      zeros: [
        { curve_id: "c1", x: -1.7320508, y: 0, exact_x: "-sqrt(3)" },
        { curve_id: "c1", x: 0, y: 0, exact_x: "0" },
        { curve_id: "c1", x: 1.7320508, y: 0, exact_x: "sqrt(3)" },
      ],
      extrema: [
        { curve_id: "c1", kind: "local_max", x: -1, y: 2, exact_x: "-1", exact_y: "2" },
        { curve_id: "c1", kind: "local_min", x: 1, y: -2, exact_x: "1", exact_y: "-2" },
      ],
      intersections: [],
      integral: { curve_id: "c1", x0: 0, x1: 2, value: -2, exact: "-2" },
    },
  },
};

describe("Boost #6C: LectureQuickCheckOverlay (10s QuickCheck & End-of-Lecture Closure)", () => {
  it("counts down 10s, supports pause/resume, and allows non-blocking skip at any moment", () => {
    vi.useFakeTimers();
    const onSkip = vi.fn();
    const onElapsed = vi.fn();

    render(
      <LectureQuickCheckOverlay
        mode="quick_check"
        quickCheck={SAMPLE_QUICK_CHECK}
        countdownSeconds={10}
        onSkip={onSkip}
        onCountdownElapsed={onElapsed}
      />,
    );

    expect(screen.getByTestId("quickcheck-countdown-value").textContent).toBe("10s");
    const progressEl = screen.getByRole("progressbar");
    expect(progressEl).toHaveAttribute("value", "10");

    // Tick 2 seconds
    act(() => {
      vi.advanceTimersByTime(2000);
    });
    expect(screen.getByTestId("quickcheck-countdown-value").textContent).toBe("8s");

    // Pause timer -> time stops decreasing
    const pauseBtn = screen.getByTestId("quickcheck-pause-countdown");
    fireEvent.click(pauseBtn);
    expect(pauseBtn).toHaveAttribute("aria-pressed", "true");
    act(() => {
      vi.advanceTimersByTime(4000);
    });
    expect(screen.getByTestId("quickcheck-countdown-value").textContent).toBe("8s");

    // Resume and let countdown reach 0 -> non-blocking elapsed notice
    fireEvent.click(pauseBtn);
    act(() => {
      vi.advanceTimersByTime(8000);
    });
    expect(screen.getByTestId("quickcheck-countdown-value").textContent).toBe("0s");
    expect(onElapsed).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("quickcheck-elapsed-hint")).toBeInTheDocument();

    // One-click Skip never blocks playback
    fireEvent.click(screen.getByTestId("quickcheck-skip-btn"));
    expect(onSkip).toHaveBeenCalledTimes(1);
  });

  it("submits quickcheck answer, shows instant explanation, and invokes continue playback", async () => {
    const onContinue = vi.fn();
    render(
      <LectureQuickCheckOverlay
        mode="quick_check"
        quickCheck={SAMPLE_QUICK_CHECK}
        onContinue={onContinue}
      />,
    );

    fireEvent.change(screen.getByTestId("quickcheck-answer-input"), {
      target: { value: "0" },
    });
    fireEvent.click(screen.getByTestId("quickcheck-submit-btn"));

    await waitFor(() => {
      expect(screen.getByTestId("quickcheck-feedback-panel")).toBeInTheDocument();
    });
    expect(screen.getByTestId("quickcheck-feedback-panel").textContent).toContain("驻点");
    expect(screen.getByTestId("quickcheck-feedback-icon-correct")).toBeInTheDocument();
    expect(screen.queryByTestId("quickcheck-feedback-icon-review")).toBeNull();

    fireEvent.click(screen.getByTestId("quickcheck-continue-btn"));
    expect(onContinue).toHaveBeenCalledTimes(1);
  });

  it("executes end-of-lecture one-click closure, shows FSRS-6 badge, and grades isomorphic variant in-place", async () => {
    const mockResult: LectureClosureResult = {
      notebook_item_id: 42,
      fsrs_scheduled: true,
      mutates_verified_mastered: false,
      fsrs_state: {
        scheduler_version: "fsrs-6",
        card_state: "new",
        interval_days: 1,
        review_count: 0,
      },
      isomorphic_variant: {
        variant_id: "iso_42_ucalc",
        source_notebook_item_id: 42,
        subject_id: "u_calc",
        question_mode: "choice",
        question: "【同构变式】已知 $f(x) = x^3 - 12x$，其极小值点的横坐标为？",
        options: { A: "2", B: "-2", C: "4", D: "0" },
        expected_answer: "A",
        accepted_variants: ["A", "2"],
        hint: "令一阶导数 3x^2 - 12 = 0 并检查二阶导符号。",
        explanation: "f'(x) = 3(x-2)(x+2)=0，f''(2)=12>0，故 x=2 为极小值点。",
        verification_summary: {
          subject_id: "u_calc",
          engine_type: "sympy_symbolic",
          verified: true,
          verified_quantities: [{ label: "x_min", value: "2" }],
          steps: [{ index: 1, title: "SymPy 一阶导求解", result: "x = ±2" }],
        },
      },
    };
    const onCollect = vi.fn().mockResolvedValue(mockResult);

    render(
      <LectureQuickCheckOverlay
        mode="end_card"
        closureSource={{
          question: "已知 f(x) = x**3 - 3*x，求其极小值点。",
          correct_answer: "x = 1",
          subject_id: "u_calc",
        }}
        onCollectAndGenerate={onCollect}
      />,
    );

    fireEvent.click(screen.getByTestId("lecture-closure-trigger"));

    await waitFor(() => {
      expect(screen.getByTestId("lecture-closure-fsrs-badge")).toBeInTheDocument();
      expect(screen.getByTestId("lecture-closure-variant-panel")).toBeInTheDocument();
    });
    expect(onCollect).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("lecture-closure-fsrs-badge").textContent).toContain("已安排复习");
    expect(screen.getByTestId("lecture-closure-fsrs-badge").textContent).not.toContain("FSRS-6");
    expect(screen.getByTestId("lecture-closure-variant-panel").textContent).toContain("#42");

    // Toggle hint
    fireEvent.click(screen.getByTestId("lecture-closure-hint-toggle"));
    expect(screen.getByTestId("lecture-closure-hint-text").textContent).toContain("3x^2 - 12");

    // Answer the isomorphic variant in-place
    fireEvent.click(screen.getByTestId("lecture-closure-variant-option-A"));
    await waitFor(() => {
      expect(screen.getByTestId("lecture-closure-variant-result")).toBeInTheDocument();
    });
    expect(screen.getByTestId("lecture-closure-variant-result").textContent).toContain("变式答对");
  });

  it("shows retryable error state when end-card closure request fails and supports choice-mode QuickCheck", async () => {
    const failingCollect = vi.fn().mockRejectedValueOnce(new Error("Network offline"));
    const { unmount } = render(
      <LectureQuickCheckOverlay
        mode="end_card"
        closureSource={{ question: "测试闭环异常重试", subject_id: "h_phys" }}
        onCollectAndGenerate={failingCollect}
      />,
    );
    fireEvent.click(screen.getByTestId("lecture-closure-trigger"));
    await waitFor(() => {
      expect(screen.getByTestId("lecture-closure-error-retry")).toBeInTheDocument();
    });
    unmount();

    const onSubmit = vi.fn().mockResolvedValue({
      correct: false,
      explanation: "注意二阶导符号，极小值点在 x = 1。",
    });
    render(
      <LectureQuickCheckOverlay
        mode="quick_check"
        quickCheck={SAMPLE_QUICK_CHECK}
        quickCheckOptions={{ A: "0", B: "3", C: "-3", D: "1" }}
        onSubmitAnswer={onSubmit}
      />,
    );
    fireEvent.click(screen.getByTestId("quickcheck-option-B"));
    await waitFor(() => {
      expect(screen.getByTestId("quickcheck-feedback-panel")).toBeInTheDocument();
    });
    expect(onSubmit).toHaveBeenCalledWith("B");
    expect(screen.getByTestId("quickcheck-feedback-panel").textContent).toContain("二阶导符号");
    expect(screen.getByTestId("quickcheck-feedback-icon-review")).toBeInTheDocument();
    expect(screen.queryByTestId("quickcheck-feedback-icon-correct")).toBeNull();
  });

  it("fires onCountdownElapsed once across re-renders, handles submit errors, and resets closure state on source change", async () => {
    vi.useFakeTimers();
    const onElapsed = vi.fn();
    const { rerender, unmount } = render(
      <LectureQuickCheckOverlay
        mode="quick_check"
        quickCheck={SAMPLE_QUICK_CHECK}
        countdownSeconds={2}
        onCountdownElapsed={() => onElapsed()}
      />,
    );
    act(() => {
      vi.advanceTimersByTime(2000);
    });
    expect(onElapsed).toHaveBeenCalledTimes(1);

    // Parent re-renders with a fresh inline callback after timer hit 0 -> MUST NOT re-fire
    rerender(
      <LectureQuickCheckOverlay
        mode="quick_check"
        quickCheck={SAMPLE_QUICK_CHECK}
        countdownSeconds={2}
        onCountdownElapsed={() => onElapsed()}
      />,
    );
    expect(onElapsed).toHaveBeenCalledTimes(1);
    unmount();
    vi.useRealTimers();

    // Rejected onSubmitAnswer surfaces clean error without unhandled rejection
    const failingSubmit = vi.fn().mockRejectedValue(new Error("Verifier offline"));
    const { unmount: unmountErr } = render(
      <LectureQuickCheckOverlay
        mode="quick_check"
        quickCheck={SAMPLE_QUICK_CHECK}
        onSubmitAnswer={failingSubmit}
      />,
    );
    fireEvent.change(screen.getByTestId("quickcheck-answer-input"), {
      target: { value: "0" },
    });
    fireEvent.click(screen.getByTestId("quickcheck-submit-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("quickcheck-submit-error")).toBeInTheDocument();
    });
    expect(screen.getByTestId("quickcheck-submit-error").textContent).toContain("Verifier offline");
    unmountErr();

    // Changing closureSource resets previous closure result; empty source disables trigger
    const mockClosure: LectureClosureResult = {
      notebook_item_id: 99,
      fsrs_scheduled: true,
      isomorphic_variant: {
        variant_id: "v_99",
        question_mode: "choice",
        question: "变式 Q1",
        options: { A: "1", B: "2" },
        expected_answer: "A",
      },
    };
    const { rerender: rerenderEnd } = render(
      <LectureQuickCheckOverlay
        mode="end_card"
        closureSource={{ question: "第一题", deck_id: "d1", frame_id: "f1" }}
        onCollectAndGenerate={vi.fn().mockResolvedValue(mockClosure)}
      />,
    );
    fireEvent.click(screen.getByTestId("lecture-closure-trigger"));
    await waitFor(() => {
      expect(screen.getByTestId("lecture-closure-variant-panel")).toBeInTheDocument();
    });
    rerenderEnd(
      <LectureQuickCheckOverlay
        mode="end_card"
        closureSource={{ question: "第二题", deck_id: "d2", frame_id: "f2" }}
        onCollectAndGenerate={vi.fn().mockResolvedValue(mockClosure)}
      />,
    );
    expect(screen.queryByTestId("lecture-closure-variant-panel")).toBeNull();
    expect(screen.getByTestId("lecture-closure-trigger")).not.toBeDisabled();

    rerenderEnd(<LectureQuickCheckOverlay mode="end_card" closureSource={null} />);
    expect(screen.getByTestId("lecture-closure-trigger")).toBeDisabled();
  });
});

describe("Boost #6C: DeterministicVerificationBadge (10 STEM subjects × 4 surfaces)", () => {
  const ALL_10_SUBJECTS: StemSubjectId[] = [
    "j_math",
    "h_math",
    "u_calc",
    "u_linalg",
    "u_prob",
    "j_phys",
    "h_phys",
    "j_chem",
    "h_chem",
    "h_bio",
  ];
  const ALL_4_SURFACES: VerificationSurface[] = [
    "chat",
    "whiteboard",
    "practice",
    "reading",
  ];

  it("renders all 10 STEM subjects across all 4 surfaces and expands exact quantities & steps", () => {
    for (let i = 0; i < ALL_10_SUBJECTS.length; i++) {
      const sid = ALL_10_SUBJECTS[i];
      const surface = ALL_4_SURFACES[i % ALL_4_SURFACES.length];
      const meta = TEN_SUBJECT_VERIFIER_META[sid];

      const { unmount } = render(
        <DeterministicVerificationBadge
          subjectId={sid}
          surface={surface}
          elapsedMs={95 + i}
          verifiedQuantities={[{ label: "核心结果", value: `${i + 1}`, unit: "" }]}
          steps={[{ index: 1, title: `${meta.defaultZh}确定性核验`, result: "PASS" }]}
        />,
      );

      const root = screen.getByTestId("deterministic-verification-badge");
      expect(root).toHaveAttribute("data-subject-id", sid);
      expect(root).toHaveAttribute("data-surface", surface);
      expect(root).toHaveAttribute("data-engine-type", meta.engineType);
      expect(root).toHaveAttribute("data-verified", "true");

      const trigger = screen.getByTestId("deterministic-verification-trigger");
      expect(trigger).toHaveAttribute("aria-expanded", "false");
      expect(trigger.textContent).toContain(meta.defaultZh);
      expect(screen.queryByTestId("deterministic-verification-details")).toBeNull();

      // Expand details
      fireEvent.click(trigger);
      expect(trigger).toHaveAttribute("aria-expanded", "true");
      const details = screen.getByTestId("deterministic-verification-details");
      expect(details.textContent).toContain("核心结果");
      expect(details.textContent).toContain(`${meta.defaultZh}确定性核验`);

      // Collapse again
      fireEvent.click(trigger);
      expect(trigger).toHaveAttribute("aria-expanded", "false");
      unmount();
    }
  });

  it("renders honest unverified state when verified is false", () => {
    render(
      <DeterministicVerificationBadge
        subjectId="h_chem"
        surface="practice"
        verified={false}
      />,
    );
    expect(screen.getByTestId("deterministic-verification-badge")).toHaveAttribute(
      "data-verified",
      "false",
    );
    expect(screen.getByTestId("deterministic-verification-trigger").textContent).toContain(
      "待复核",
    );
  });

  it("handles unexpected runtime engine/surface gracefully and displays custom summary engine label", () => {
    render(
      <DeterministicVerificationBadge
        subjectId="u_linalg"
        // @ts-expect-error testing runtime resilience against unexpected backend strings
        engineType="unknown_engine"
        // @ts-expect-error testing runtime resilience against unexpected backend strings
        surface="unknown_surface"
        summary={{
          subject_id: "u_linalg",
          engine_type: "sympy_symbolic",
          engine_label_zh: "SymPy 矩阵符号验算",
          verified: true,
        }}
        defaultOpen
      />,
    );
    expect(screen.getByTestId("deterministic-verification-details").textContent).toContain(
      "SymPy 矩阵符号验算",
    );
  });
});

describe("Boost #6C: NumericCurvePreviewCard (FunctionMicroElement reuse + non-clearing degradation)", () => {
  it("renders curves, shaded area, annotations, elapsed timing, and top-right DeterministicVerificationBadge", () => {
    render(
      <NumericCurvePreviewCard
        initialData={SAMPLE_CURVE_RESPONSE}
        subjectId="u_calc"
      />,
    );

    const card = screen.getByTestId("numeric-curve-preview-card");
    expect(card.className).toContain("border-0");
    const chartSection = screen.getByTestId("wb-chart-function_micro_element");
    const chartSvg = chartSection.querySelector('svg[role="img"]');
    expect(chartSvg).not.toBeNull();
    expect(screen.getByTestId("numeric-curve-elapsed").textContent).toContain("842");
    expect(screen.getByTestId("deterministic-verification-badge")).toHaveAttribute(
      "data-subject-id",
      "u_calc",
    );
    expect(chartSvg!.querySelectorAll("polyline").length).toBe(1);
    expect(chartSvg!.querySelectorAll("circle").length).toBe(3);
    expect(chartSvg!.querySelector("path")).not.toBeNull();
    expect(screen.getByTestId("numeric-curve-landmarks-bar").textContent).toContain("-sqrt(3)");
  });

  it("preserves previously rendered curve canvas when a subsequent fetch fails or returns empty curves", async () => {
    const failingFetch = vi
      .fn()
      .mockRejectedValueOnce(new Error("Expression rejected by pure-math sandbox"))
      .mockResolvedValueOnce({
        ...SAMPLE_CURVE_RESPONSE,
        curves: [],
      })
      .mockResolvedValueOnce({
        ...SAMPLE_CURVE_RESPONSE,
        title_zh: "sin(x)/x 数值曲线",
        verification_meta: {
          ...SAMPLE_CURVE_RESPONSE.verification_meta,
          elapsed_ms: 615,
        },
      });

    const { rerender } = render(
      <NumericCurvePreviewCard
        initialData={SAMPLE_CURVE_RESPONSE}
        subjectId="h_math"
        fetchCurve={failingFetch}
      />,
    );

    // Canvas is rendered initially
    const initialChartSvg = screen
      .getByTestId("wb-chart-function_micro_element")
      .querySelector('svg[role="img"]');
    expect(initialChartSvg!.querySelectorAll("polyline").length).toBe(1);

    // 1) Network/400 rejection preserves previous canvas
    rerender(
      <NumericCurvePreviewCard
        initialData={SAMPLE_CURVE_RESPONSE}
        request={{ expressions: ["__import__('os')"], x_range: [-3, 3] }}
        subjectId="h_math"
        fetchCurve={failingFetch}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("numeric-curve-degraded-banner")).toBeInTheDocument();
    });
    expect(screen.getByTestId("numeric-curve-degraded-banner").textContent).toContain(
      "pure-math sandbox",
    );
    // CRITICAL INVARIANT: previous curve canvas is STILL rendered and non-empty
    expect(
      screen
        .getByTestId("wb-chart-function_micro_element")
        .querySelectorAll('svg[role="img"] polyline').length,
    ).toBe(1);

    // 2) Malformed/empty curves response ALSO preserves previous canvas
    fireEvent.click(screen.getByTestId("numeric-curve-degraded-retry"));
    await waitFor(() => {
      expect(screen.getByTestId("numeric-curve-degraded-banner").textContent).toContain(
        "返回曲线为空",
      );
    });
    expect(
      screen
        .getByTestId("wb-chart-function_micro_element")
        .querySelectorAll('svg[role="img"] polyline').length,
    ).toBe(1);

    // 3) Retry recovers cleanly and clears degradation alert
    fireEvent.click(screen.getByTestId("numeric-curve-degraded-retry"));
    await waitFor(() => {
      expect(screen.queryByTestId("numeric-curve-degraded-banner")).toBeNull();
    });
    expect(screen.getByTestId("numeric-curve-elapsed").textContent).toContain("615");
  });

  it("renders graceful empty fallback when the very first load fails with no prior canvas", async () => {
    const failFirst = vi.fn().mockRejectedValue(new Error("HTTP 400"));
    render(
      <NumericCurvePreviewCard
        request={{ expressions: ["bad_expr"], x_range: [-2, 2] }}
        fetchCurve={failFirst}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("numeric-curve-empty-fallback")).toBeInTheDocument();
    });
    expect(screen.getByTestId("numeric-curve-empty-fallback").textContent).toContain("HTTP 400");
  });

  it("renders singularities, respects custom surface, and does not wipe degraded state on identical initialData re-render", async () => {
    const withSingularity: NumericCurveApiResponse = {
      ...SAMPLE_CURVE_RESPONSE,
      verification_meta: {
        ...SAMPLE_CURVE_RESPONSE.verification_meta,
        exact_landmarks: {
          ...SAMPLE_CURVE_RESPONSE.verification_meta.exact_landmarks,
          singularities: [{ curve_id: "c1", x: 0, y: 1, kind: "removable", exact_x: "0", limit: "1" }],
        },
      },
    };
    const failFetch = vi.fn().mockRejectedValue(new Error("Timeout 408"));
    const { rerender } = render(
      <NumericCurvePreviewCard
        initialData={{ ...withSingularity }}
        request={{ expressions: ["sin(x)/x"], x_range: [-4, 4] }}
        subjectId="u_calc"
        surface="chat"
        fetchCurve={failFetch}
      />,
    );
    await waitFor(() => {
      expect(screen.getByTestId("numeric-curve-degraded-banner")).toBeInTheDocument();
    });
    expect(screen.getByTestId("deterministic-verification-badge")).toHaveAttribute(
      "data-surface",
      "chat",
    );
    expect(screen.getByTestId("numeric-curve-landmarks-bar").textContent).toContain("奇点");

    // Re-rendering with a fresh shallow-cloned identical initialData object MUST NOT wipe degradedError
    rerender(
      <NumericCurvePreviewCard
        initialData={{ ...withSingularity }}
        request={{ expressions: ["sin(x)/x"], x_range: [-4, 4] }}
        subjectId="u_calc"
        surface="chat"
        fetchCurve={failFetch}
      />,
    );
    expect(screen.getByTestId("numeric-curve-degraded-banner")).toBeInTheDocument();
    expect(screen.getByTestId("numeric-curve-degraded-banner").textContent).toContain("Timeout 408");
  });

  it("updates rendered canvas when initialData curve point coordinates change even with identical metadata", () => {
    const shiftedPoints: NumericCurveApiResponse = {
      ...SAMPLE_CURVE_RESPONSE,
      curves: [
        {
          ...SAMPLE_CURVE_RESPONSE.curves[0],
          points: [
            [-2, 3],
            [-1, -1],
            [0, 2],
            [1, 4],
            [2, -3],
          ],
        },
      ],
    };

    const { rerender } = render(
      <NumericCurvePreviewCard
        initialData={SAMPLE_CURVE_RESPONSE}
        subjectId="u_calc"
      />,
    );

    const beforePts = screen
      .getByTestId("wb-chart-function_micro_element")
      .querySelector('svg[role="img"] polyline')
      ?.getAttribute("points");
    expect(beforePts).toBeTruthy();

    rerender(
      <NumericCurvePreviewCard
        initialData={shiftedPoints}
        subjectId="u_calc"
      />,
    );

    const afterPts = screen
      .getByTestId("wb-chart-function_micro_element")
      .querySelector('svg[role="img"] polyline')
      ?.getAttribute("points");
    expect(afterPts).toBeTruthy();
    expect(afterPts).not.toBe(beforePts);
  });

  it("ignores stale async QuickCheck submit after check_id change, guards NaN countdown, and avoids duplicate badge units/labels", async () => {
    // 1) Stale async submit from QuickCheck #1 must not leak into QuickCheck #2
    let resolveFirst!: (val: { correct: boolean; explanation: string }) => void;
    const firstSubmit = vi.fn(
      () =>
        new Promise<{ correct: boolean; explanation: string }>((resolve) => {
          resolveFirst = resolve;
        }),
    );

    const { rerender, unmount } = render(
      <LectureQuickCheckOverlay
        mode="quick_check"
        quickCheck={SAMPLE_QUICK_CHECK}
        countdownSeconds={Number.NaN}
        onSubmitAnswer={firstSubmit}
      />,
    );
    expect(screen.getByTestId("quickcheck-countdown-value").textContent).toBe("10s");

    fireEvent.change(screen.getByTestId("quickcheck-answer-input"), {
      target: { value: "0" },
    });
    fireEvent.click(screen.getByTestId("quickcheck-submit-btn"));

    rerender(
      <LectureQuickCheckOverlay
        mode="quick_check"
        quickCheck={{
          ...SAMPLE_QUICK_CHECK,
          check_id: "qc_inflection_2",
          question_zh: "第二道快检题",
        }}
        onSubmitAnswer={vi.fn()}
      />,
    );

    await act(async () => {
      resolveFirst({ correct: true, explanation: "第一题的延迟反馈" });
    });
    expect(screen.queryByTestId("quickcheck-feedback-panel")).toBeNull();
    unmount();

    // 2) DeterministicVerificationBadge honors overridden engineType in details & avoids "12 N N" duplicate unit
    const { unmount: unmountBadge } = render(
      <DeterministicVerificationBadge
        subjectId="h_phys"
        engineType="sympy_symbolic"
        elapsedMs={-5}
        summary={{
          subject_id: "h_phys",
          engine_type: "physics_dimensional",
          engine_label_zh: "物理量纲与守恒律验算",
          verified: true,
        }}
        verifiedQuantities={[{ label: "F", value: "12 N", unit: "N" }]}
        defaultOpen
      />,
    );
    const details = screen.getByTestId("deterministic-verification-details");
    expect(details.textContent).toContain("SymPy 符号验算");
    expect(details.textContent).not.toContain("物理量纲与守恒律验算");
    expect(screen.getByTestId("deterministic-quantity-0").textContent).toContain("12 N");
    expect(screen.getByTestId("deterministic-quantity-0").textContent).not.toContain("12 N N");
    expect(screen.getByTestId("deterministic-verification-trigger").textContent).not.toContain("-5ms");
    unmountBadge();

    // 3) Clearing NumericCurvePreviewCard request to null cancels stale in-flight fetch & empty verified_quantities falls back to landmarks
    let resolveCurve!: (val: NumericCurveApiResponse) => void;
    const pendingFetch = vi.fn(
      () =>
        new Promise<NumericCurveApiResponse>((resolve) => {
          resolveCurve = resolve;
        }),
    );
    const withEmptySummaryQty: NumericCurveApiResponse = {
      ...SAMPLE_CURVE_RESPONSE,
      verification_summary: {
        subject_id: "u_calc",
        engine_type: "sympy_symbolic",
        verified: true,
        verified_quantities: [],
      },
    };
    const { rerender: rerenderCard } = render(
      <NumericCurvePreviewCard
        initialData={withEmptySummaryQty}
        request={{ expressions: ["sin(x)"], x_range: [-3, 3] }}
        fetchCurve={pendingFetch}
      />,
    );
    expect(screen.getByTestId("numeric-curve-loading")).toBeInTheDocument();

    // Cancel request -> loading clears and late response is ignored
    rerenderCard(<NumericCurvePreviewCard initialData={withEmptySummaryQty} request={null} fetchCurve={pendingFetch} />);
    expect(screen.queryByTestId("numeric-curve-loading")).toBeNull();
    await act(async () => {
      resolveCurve({ ...SAMPLE_CURVE_RESPONSE, title_zh: "STALE_CURVE" });
    });
    expect(screen.getByTestId("wb-chart-function_micro_element").textContent).not.toContain("STALE_CURVE");

    // Expanding badge confirms fallback to derivedQuantities from landmarks
    fireEvent.click(screen.getByTestId("deterministic-verification-trigger"));
    expect(screen.getByTestId("deterministic-verification-details").textContent).toContain("(-1, 2)");
  });
});
