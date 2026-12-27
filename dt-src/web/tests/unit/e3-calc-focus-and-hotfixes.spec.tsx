import React from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import { placeLabels } from "../../kit-runtime/label-placer";
import { Calc300Arena } from "@/features/calc-drill/components/Calc300Arena";
import { CalcWeaknessRadar } from "@/features/calc-drill/components/CalcWeaknessRadar";
import { fetchCalcCurriculum } from "@/features/calc-drill/transport/calc-drill-api";
import { fetchWeeklyFocusSummary } from "@/features/focus-ledger/transport/focus-ledger-api";
import {
  resolveFocusSurfaceFromRoute,
  SilentFocusTracker,
} from "@/features/focus-ledger/components/SilentFocusTracker";
import { WeeklyFocusSummaryCard } from "@/features/focus-ledger/components/WeeklyFocusSummaryCard";
import { MasteryStudy } from "@/components/space/learning/MasteryStudy";
import type {
  MasteryTopic,
  StepScaffoldSessionResponse,
} from "@/lib/learning-api";

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  pathname: "/learning/reading",
  search: "",
  topic: null as MasteryTopic | null,
  startStepScaffoldSession: vi.fn(),
  fetchAllProgress: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => mocks.pathname,
  useSearchParams: () => new URLSearchParams(mocks.search),
}));

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    ...rest
  }: {
    href: string;
    children: React.ReactNode;
    [k: string]: unknown;
  }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

vi.mock("@/shared/api/client", async (orig) => {
  const actual = await orig<typeof import("@/shared/api/client")>();
  return {
    ...actual,
    apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
    apiUrl: (p: string) => p,
  };
});

vi.mock("@/shared/ui/InlineMathText", () => ({
  InlineMathText: ({ text }: { text: string }) => <span>{text}</span>,
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

vi.mock("@/hooks/useActiveWorkspaceId", () => ({
  useActiveWorkspaceId: () => "ws_e3",
}));

vi.mock("@/hooks/useAuthStatus", () => ({
  useAuthStatus: () => ({
    loading: false,
    enabled: false,
    authenticated: true,
    isAdmin: false,
    userId: "local",
    statusAvailable: true,
    learningPolicy: null,
  }),
}));

vi.mock("@/lib/learning-api", async (orig) => {
  const actual = await orig<typeof import("@/lib/learning-api")>();
  return {
    ...actual,
    startStepScaffoldSession: (...args: unknown[]) =>
      mocks.startStepScaffoldSession(...args),
    fetchAllProgress: (...args: unknown[]) => mocks.fetchAllProgress(...args),
    fetchMasteryAskHint: vi.fn().mockResolvedValue(""),
    fetchWeeklyPacingPlan: vi.fn().mockResolvedValue(null),
  };
});

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: {
      messages: [],
      selectedBranches: {},
      isStreaming: false,
      sessionId: "sess_e3_1",
      workspaceId: "ws_e3",
      activeCapability: "",
      language: "zh",
      knowledgeBases: [],
    },
    sendMessage: vi.fn(),
    submitUserReply: vi.fn(),
    regenerateLastMessage: vi.fn(),
    resendLastMessage: vi.fn(),
    deleteTurn: vi.fn(),
    discardFailedSubmission: vi.fn(),
    retryFailedSubmission: vi.fn(),
    editMessage: vi.fn(),
    switchBranch: vi.fn(),
    loadMessageTrace: vi.fn(),
    releaseMessageTrace: vi.fn(),
    setMasterySessionMode: vi.fn(),
  }),
}));

vi.mock("@/hooks/useMasteryStudySession", () => ({
  useMasteryStudySession: () => ({
    topic: mocks.topic,
    topicError: null,
    knowledgeBases: [],
    sessionError: null,
    sessionLoading: false,
    sessionMode: "study" as const,
    refreshTopic: vi.fn(),
  }),
}));

vi.mock("@/hooks/useResearchOutlineContinuation", () => ({
  useResearchOutlineContinuation: () => vi.fn(),
}));

vi.mock("@/hooks/useMasteryOpening", () => ({
  useMasteryOpening: () => undefined,
}));

vi.mock("@/components/chat/home/LazySessionViewerPanel", () => ({
  default: () => <div data-testid="mock-session-viewer" />,
}));

vi.mock("@/components/chat/home/ChatViewerBridges", () => ({
  ChatViewerBridges: () => null,
}));

vi.mock("@/components/voice/SelectionSpeechToolbar", () => ({
  SelectionSpeechToolbar: () => null,
}));

vi.mock("@/components/space/learning/MasteryComposer", () => ({
  MasteryComposer: () => <div data-testid="mock-mastery-composer" />,
}));

function mockJsonOk(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as Response;
}

function makeTopic(): MasteryTopic {
  return {
    path_id: "path_e3_calc",
    name: "高等数学",
    atlas_subject_id: "u_calc",
    placement_completed: true,
    metadata: { status: "active", goal: "考研高数", description: "" },
    map: {
      name: "高等数学",
      counts: { mastered: 0, learning: 1, new: 0, total: 1 },
      due_reviews: 0,
      complete: false,
      modules: [
        {
          id: "u01",
          name: "极限与连续",
          knowledge_points: [
            {
              id: "u_calc.u01.t05.s2",
              name: "重要极限",
              status: "learning",
              prerequisite_ids: [],
            },
          ],
        },
      ],
    },
    next: {
      action: "study",
      knowledge_point_id: "",
      knowledge_point_name: "",
      reason: "",
    },
    sources: [],
    reviews: [],
    updated_at: 100,
  } as unknown as MasteryTopic;
}

function makeStepSession(): StepScaffoldSessionResponse {
  return {
    session_id: "step_e3_ok",
    path_id: "path_e3_calc",
    problem_id: "prob_e3_1",
    atlas_kc_id: "u_calc.u01.t05.s2",
    subject_id: "u_calc",
    unit_id: "u01",
    kc_name_zh: "重要极限计算",
    mode: "L1",
    phase: "p4_l1_scaffold",
    discipline_family: "math",
    mastery_tier: "unseen",
    stem_zh: "求 $\\lim_{x\\to 0}\\frac{\\sin x}{x}$",
    stem_en: "",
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
        kc_id: "u_calc.u01.t05.s2",
        prompt_zh: "给出极限值",
        prompt_en: "",
        answer_type: "numeric",
        options: [],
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
    visualizer_engine: "none",
    visualizer_template_id: "",
  };
}

beforeAll(() => {
  initI18n("zh");
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
});

beforeEach(() => {
  vi.clearAllMocks();
  mocks.pathname = "/learning/reading";
  mocks.search = "";
  mocks.topic = makeTopic();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("E3 T3: P0 Director Fix, P1 Kit Labels, Calc-300 UI & Silent Focus Tracker", () => {
  it("1) Live P0: MasteryStudy director stage=practice does not cancel in-flight auto-launch and renders retry on error", async () => {
    let resolveFirst!: (v: StepScaffoldSessionResponse) => void;
    const pendingFirst = new Promise<StepScaffoldSessionResponse>((r) => {
      resolveFirst = r;
    });
    mocks.startStepScaffoldSession.mockReturnValueOnce(pendingFirst);

    const { unmount } = render(
      <MasteryStudy
        pathId="path_e3_calc"
        initialKcId="u_calc.u01.t05.s2"
        initialStage="practice"
        directorSessionId="dir_1"
        directorItemId="item_1"
      />,
    );

    await waitFor(() => {
      expect(mocks.startStepScaffoldSession).toHaveBeenCalledTimes(1);
    });

    await act(async () => {
      resolveFirst(makeStepSession());
      await Promise.resolve();
    });

    expect(await screen.findByTestId("step-scaffold-card")).toBeInTheDocument();
    unmount();

    // Error / empty recovery even when waypoint.id is empty
    mocks.startStepScaffoldSession
      .mockRejectedValueOnce(new Error("Director network failure"))
      .mockResolvedValueOnce(makeStepSession());

    render(
      <MasteryStudy
        pathId="path_e3_calc"
        initialKcId="u_calc.u01.t05.s2"
        initialStage="practice"
        directorSessionId="dir_2"
        directorItemId="item_2"
      />,
    );

    const retryBtn = await screen.findByTestId("director-practice-retry-btn");
    expect(screen.getByTestId("director-practice-error-banner")).toHaveTextContent(
      "Director network failure",
    );

    fireEvent.click(retryBtn);
    expect(await screen.findByTestId("step-scaffold-card")).toBeInTheDocument();
    expect(mocks.startStepScaffoldSession).toHaveBeenCalledTimes(3);
  });

  it("1b) Live P0 regression: MasteryStudy direct-link stage=practice keeps in-flight auto-launch response across dependency churn during hydration", async () => {
    let resolveInFlight!: (v: StepScaffoldSessionResponse) => void;
    const pendingInFlight = new Promise<StepScaffoldSessionResponse>((r) => {
      resolveInFlight = r;
    });
    mocks.startStepScaffoldSession.mockReturnValueOnce(pendingInFlight);

    const { rerender } = render(
      <MasteryStudy
        pathId="path_e3_calc"
        initialKcId="u_calc.u01.t05.s2"
        initialStage="practice"
      />,
    );

    await waitFor(() => {
      expect(mocks.startStepScaffoldSession).toHaveBeenCalledTimes(1);
    });

    // Simulate effect dependency churn (e.g. directorSessionId / hydration update) while HTTP request is in flight
    rerender(
      <MasteryStudy
        pathId="path_e3_calc"
        initialKcId="u_calc.u01.t05.s2"
        initialStage="practice"
        directorSessionId=""
      />,
    );

    await act(async () => {
      resolveInFlight(makeStepSession());
      await Promise.resolve();
    });

    expect(await screen.findByTestId("step-scaffold-card")).toBeInTheDocument();
    expect(mocks.startStepScaffoldSession).toHaveBeenCalledTimes(1);
  });

  it("1c) Live P0 regression: MasteryStudy re-launches same KC after switching KC/stage and drops stale in-flight launch on stage leave", async () => {
    mocks.startStepScaffoldSession
      .mockResolvedValueOnce({ ...makeStepSession(), session_id: "sess_kc_a_1", atlas_kc_id: "u_calc.u01.t05.s2" })
      .mockResolvedValueOnce({ ...makeStepSession(), session_id: "sess_kc_a_2", atlas_kc_id: "u_calc.u01.t05.s2" });

    const { rerender } = render(
      <MasteryStudy
        pathId="path_e3_calc"
        initialKcId="u_calc.u01.t05.s2"
        initialStage="practice"
      />,
    );

    expect(await screen.findByTestId("step-scaffold-card")).toBeInTheDocument();
    expect(mocks.startStepScaffoldSession).toHaveBeenCalledTimes(1);

    // Navigate on the same path to another KC in learn stage, then back to kc_A in practice stage
    rerender(
      <MasteryStudy
        pathId="path_e3_calc"
        initialKcId="u_calc.u01.t09.s1"
        initialStage="learn"
      />,
    );
    rerender(
      <MasteryStudy
        pathId="path_e3_calc"
        initialKcId="u_calc.u01.t05.s2"
        initialStage="practice"
      />,
    );

    await waitFor(() => {
      expect(mocks.startStepScaffoldSession).toHaveBeenCalledTimes(2);
    });
    expect(await screen.findByTestId("step-scaffold-card")).toBeInTheDocument();

    // Switching stage from practice -> learn while a launch is in-flight must drop the stale session
    cleanup();
    mocks.startStepScaffoldSession.mockReset();
    let resolveStale!: (v: StepScaffoldSessionResponse) => void;
    const stalePending = new Promise<StepScaffoldSessionResponse>((r) => {
      resolveStale = r;
    });
    mocks.startStepScaffoldSession
      .mockReturnValueOnce(stalePending)
      .mockResolvedValueOnce({ ...makeStepSession(), session_id: "sess_fresh_after_learn", atlas_kc_id: "u_calc.u01.t05.s2" });

    const { rerender: rerender2 } = render(
      <MasteryStudy
        pathId="path_e3_calc"
        initialKcId="u_calc.u01.t05.s2"
        initialStage="practice"
      />,
    );
    await waitFor(() => {
      expect(mocks.startStepScaffoldSession).toHaveBeenCalledTimes(1);
    });

    // Leave practice stage before stale request resolves
    rerender2(
      <MasteryStudy
        pathId="path_e3_calc"
        initialKcId="u_calc.u01.t05.s2"
        initialStage="learn"
      />,
    );
    await act(async () => {
      resolveStale({ ...makeStepSession(), session_id: "sess_stale_should_drop", atlas_kc_id: "u_calc.u01.t05.s2" });
      await Promise.resolve();
    });
    expect(screen.queryByTestId("step-scaffold-card")).not.toBeInTheDocument();

    // Returning to practice stage must cleanly re-launch instead of staying locked
    rerender2(
      <MasteryStudy
        pathId="path_e3_calc"
        initialKcId="u_calc.u01.t05.s2"
        initialStage="practice"
      />,
    );
    await waitFor(() => {
      expect(mocks.startStepScaffoldSession).toHaveBeenCalledTimes(2);
    });
    expect(await screen.findByTestId("step-scaffold-card")).toBeInTheDocument();
  });

  it("2) Live P1: placeLabels penalizes self-point collision and keeps axis point labels clear of dots and x-axis", () => {
    const xAxisY = 200;
    const placed = placeLabels(
      [
        { id: "pt_x1", text: "x₁=-2", ax: 200, ay: xAxisY, nx: 0, ny: -1 },
        { id: "pt_x2", text: "x₂=2", ax: 440, ay: xAxisY, nx: 0, ny: -1 },
      ],
      [{ x1: 28, y1: xAxisY, x2: 612, y2: xAxisY }],
      { minX: 8, minY: 8, maxX: 632, maxY: 392 },
    );

    expect(placed).toHaveLength(2);
    for (const lb of placed) {
      const anchorX = lb.id === "pt_x1" ? 200 : 440;
      const halfW = lb.width * 0.5;
      const halfH = lb.height * 0.5;
      // Box must not cover its own anchor dot
      const overlapsDot =
        Math.abs(lb.x - anchorX) <= halfW + 3.5 &&
        Math.abs(lb.y - xAxisY) <= halfH + 3.5;
      expect(overlapsDot).toBe(false);
      // Box must not sit across the x-axis line
      const overlapsAxis = Math.abs(lb.y - xAxisY) < halfH;
      expect(overlapsAxis).toBe(false);
    }
  });

  it("3) Calc300Arena switches M1/M2/M3 tracks, syncs initialLevel, rerolls seed, and renders zero-spoiler + pass feedback", async () => {
    const curriculumM1 = {
      track: "M1",
      total_levels: 300,
      completed_levels: 1,
      mastered_levels: 0,
      domains: [
        {
          domain_id: "D1",
          title_zh: "极限与无穷小",
          title_en: "Limits",
          total_count: 64,
          completed_count: 1,
          levels: [
            {
              level_no: 1,
              code: "D1-001",
              title_zh: "有理化求极限",
              title_en: "Rationalize Limit",
              generator_id: "lim_rationalize",
              atlas_kc_id: "u_calc.u01.t05.s2",
              difficulty: 1,
              kaoyan_tracks: ["M1", "M2", "M3"],
              status: "available",
              best_accuracy_pct: null,
              attempts_count: 0,
              streak: 0,
            },
            {
              level_no: 2,
              code: "D1-002",
              title_zh: "等价无穷小",
              title_en: "Equivalent Infinitesimal",
              generator_id: "lim_equiv",
              atlas_kc_id: "u_calc.u01.t09.s1",
              difficulty: 2,
              kaoyan_tracks: ["M1", "M2", "M3"],
              status: "available",
              best_accuracy_pct: null,
              attempts_count: 0,
              streak: 0,
            },
          ],
        },
      ],
    };

    const curriculumM2 = {
      ...curriculumM1,
      track: "M2",
      total_levels: 260,
    };

    mocks.apiFetch.mockImplementation((url: unknown, init?: RequestInit) => {
      const s = String(url);
      if (s.includes("/curriculum?track=M2")) {
        return Promise.resolve(mockJsonOk(curriculumM2));
      }
      if (s.includes("/curriculum")) {
        return Promise.resolve(mockJsonOk(curriculumM1));
      }
      if (s.includes("/session")) {
        const body = init?.body ? JSON.parse(String(init.body)) : {};
        const seed = typeof body.seed === "number" ? body.seed : 101;
        return Promise.resolve(
          mockJsonOk({
            session_token: "tok_1",
            level_no: s.includes("/levels/2/") ? 2 : 1,
            track: body.track || "M1",
            domain_id: "D1",
            generator_id: "lim_rationalize",
            atlas_kc_id: "u_calc.u01.t05.s2",
            items: [
              {
                item_index: 0,
                seed,
                prompt_latex: `\\lim_{x\\to 0} \\frac{\\sin ${seed}x}{x}`,
                prompt_zh: "求下列极限：",
                hint_zh: "利用等价无穷小替换。",
                input_kind: "expr",
                expected_format_hint_zh: "输入最简分数或表达式",
              },
            ],
          }),
        );
      }
      if (s.includes("/grade")) {
        const body = init?.body ? JSON.parse(String(init.body)) : {};
        if (body.answer === "wrong") {
          return Promise.resolve(
            mockJsonOk({
              passed: false,
              level_no: 1,
              seed: body.seed,
              misconception_code: "uc_indef_const_c_missing",
              zero_spoiler_hint_zh: "请检查是否漏掉常数项或等价条件。",
              expected_latex: "",
              feedback_zh: "先核对无穷小替换条件。",
              level_progress: {
                status: "available",
                attempts_count: 1,
                pass_count: 0,
                best_elapsed_sec: null,
                streak: 0,
              },
              mutates_learner_kc_state: false,
            }),
          );
        }
        return Promise.resolve(
          mockJsonOk({
            passed: true,
            level_no: 1,
            seed: body.seed,
            misconception_code: null,
            zero_spoiler_hint_zh: "",
            expected_latex: "101",
            feedback_zh: "计算准确！",
            level_progress: {
              status: "completed",
              attempts_count: 2,
              pass_count: 1,
              best_elapsed_sec: 4.2,
              streak: 1,
            },
            mutates_learner_kc_state: false,
          }),
        );
      }
      return Promise.resolve(mockJsonOk({}));
    });

    const onTrackChange = vi.fn();
    const { rerender } = render(
      <Calc300Arena initialLevel={1} initialTrack="M1" onTrackChange={onTrackChange} />,
    );

    const promptBox = await screen.findByTestId("calc300-prompt");
    expect(promptBox.textContent).toContain("101");

    const field = screen.getByTestId("calc300-answer-input") as HTMLInputElement;
    fireEvent.change(field, { target: { value: "2*x+3" } });
    field.setSelectionRange(2, 3);
    fireEvent.click(screen.getByTestId("calc300-symbol-exp"));
    expect(field).toHaveValue("2*e^(x)+3");
    await waitFor(() => expect(field).toHaveFocus());
    expect(field.selectionStart).toBe(7);
    fireEvent.change(field, { target: { value: "" } });
    fireEvent.click(screen.getByTestId("calc300-symbol-log"));
    expect(field).toHaveValue("ln||");
    await waitFor(() => expect(field.selectionStart).toBe(3));
    fireEvent.change(field, { target: { value: "ln|x|" } });
    field.setSelectionRange(5, 5);
    fireEvent.click(screen.getByTestId("calc300-symbol-constant"));
    expect(field).toHaveValue("ln|x|+C");
    expect(screen.queryByTestId("calc300-feedback")).toBeNull();

    // Wrong answer -> zero-spoiler feedback
    fireEvent.change(screen.getByTestId("calc300-answer-input"), {
      target: { value: "wrong" },
    });
    fireEvent.click(screen.getByTestId("calc300-submit-btn"));
    expect(await screen.findByTestId("calc300-zero-spoiler-hint")).toHaveTextContent(
      "请检查是否漏掉常数项",
    );
    const badge = screen.getByTestId("calc300-misconception-code");
    expect(badge).toHaveAttribute(
      "data-misconception-code",
      "uc_indef_const_c_missing",
    );
    expect(badge.textContent ?? "").not.toMatch(/\buc_/);
    expect(badge.textContent ?? "").not.toBe("");

    // Passing answer -> shows next level button
    fireEvent.change(screen.getByTestId("calc300-answer-input"), {
      target: { value: "101" },
    });
    fireEvent.click(screen.getByTestId("calc300-submit-btn"));
    expect(await screen.findByTestId("calc300-next-level-btn")).toBeInTheDocument();

    // Re-roll seed updates prompt and settles loading
    fireEvent.click(screen.getByTestId("calc300-reroll-btn"));
    await waitFor(() => {
      const nextCalls = mocks.apiFetch.mock.calls.filter(([u]) =>
        String(u).includes("/session"),
      );
      expect(nextCalls.length).toBeGreaterThanOrEqual(2);
      expect(screen.getByTestId("calc300-prompt")).toBeInTheDocument();
      expect(screen.getByTestId("calc300-reroll-btn")).not.toBeDisabled();
    });

    // Sync initialLevel prop via useEffect and await settled prompt
    rerender(
      <Calc300Arena initialLevel={2} initialTrack="M1" onTrackChange={onTrackChange} />,
    );
    await waitFor(() => {
      const levelCalls = mocks.apiFetch.mock.calls.filter(([u]) =>
        String(u).includes("/levels/2/session"),
      );
      expect(levelCalls.length).toBeGreaterThanOrEqual(1);
      expect(screen.getByTestId("calc300-prompt")).toBeInTheDocument();
      expect(screen.getByTestId("calc300-reroll-btn")).not.toBeDisabled();
    });

    // Switch track M1 -> M2 and await M2 curriculum (:127) + session (:186) settle
    fireEvent.click(screen.getByTestId("calc300-track-M2"));
    expect(onTrackChange).toHaveBeenCalledWith("M2");
    await waitFor(() => {
      expect(screen.getByTestId("calc300-arena").textContent).toMatch(/1\s*\/\s*260/);
      expect(screen.getByTestId("calc300-level-2")).toBeInTheDocument();
      expect(screen.getByTestId("calc300-prompt")).toBeInTheDocument();
      expect(screen.getByTestId("calc300-reroll-btn")).not.toBeDisabled();
    });
  });

  it.each([true, false])("does not show an old grade on a new problem (response ok=%s)", async (ok) => {
    const levels = [1, 2].map((n) => ({
      level_no: n, code: "D1-00" + n, title_zh: "第" + n + "题", title_en: "Problem " + n,
      status: "available", difficulty: 1, kaoyan_tracks: ["M1"], attempts_count: 0, streak: 0,
    }));
    let complete!: (response: Response) => void;
    const pending = new Promise<Response>((resolve) => { complete = resolve; });
    const graded = vi.fn();
    mocks.apiFetch.mockImplementation((url: unknown) => {
      const route = String(url);
      if (route.includes("/curriculum")) return Promise.resolve(mockJsonOk({
        track: "M1", total_levels: 2, completed_levels: 0, mastered_levels: 0,
        domains: [{ domain_id: "D1", title_zh: "极限", title_en: "Limits",
          total_count: 2, completed_count: 0, levels }],
      }));
      if (route.includes("/grade")) return pending;
      const n = route.includes("/levels/2/") ? 2 : 1;
      return Promise.resolve(mockJsonOk({
        level_no: n, track: "M1", domain_id: "D1", items: [{
          item_index: 0, seed: n, prompt_latex: "x^" + n, prompt_zh: "问题" + n,
          expected_format_hint_zh: "输入数值", input_kind: "number", hint_zh: "先化简",
        }],
      }));
    });
    render(<Calc300Arena initialLevel={1} onAttemptGraded={graded} />);
    expect(await screen.findByTestId("calc300-prompt")).toHaveTextContent("问题1");
    fireEvent.change(screen.getByTestId("calc300-answer-input"), { target: { value: "9" } });
    fireEvent.click(screen.getByTestId("calc300-submit-btn"));
    await waitFor(() => expect(screen.getByTestId("calc300-submit-btn")).toBeDisabled());
    fireEvent.click(screen.getByTestId("calc300-level-2"));
    await waitFor(() => expect(screen.getByTestId("calc300-prompt")).toHaveTextContent("问题2"));
    await act(async () => {
      complete(ok ? mockJsonOk({
        level_no: 1, seed: 1, passed: false, feedback_zh: "旧反馈",
        level_progress: { status: "available", attempts_count: 1, streak: 0 },
      }) : mockJsonOk({ detail: "先前的评分失败" }, 503));
      await pending;
    });
    expect(screen.queryByTestId("calc300-feedback")).toBeNull();
    expect(screen.queryByText("先前的评分失败")).toBeNull();
    expect(screen.getByTestId("calc300-prompt")).toHaveTextContent("问题2");
    expect(screen.getByTestId("calc300-answer-input")).toBeEnabled();
    expect(graded).not.toHaveBeenCalled();
  });

  it("4) CalcWeaknessRadar renders 7-axis SVG radar, clickable slips, and handles empty path dispatch gracefully", async () => {
    mocks.apiFetch.mockResolvedValueOnce(
      mockJsonOk({
        track: "M1",
        total_attempts: 12,
        overall_accuracy_pct: 75.0,
        domains: [
          { domain_id: "D1", title_zh: "极限", title_en: "Limits", attempts: 4, accuracy_pct: 80, avg_elapsed_sec: 12, mastery_ratio: 0.5 },
          { domain_id: "D2", title_zh: "导数", title_en: "Derivatives", attempts: 3, accuracy_pct: 70, avg_elapsed_sec: 15, mastery_ratio: 0.4 },
          { domain_id: "D3", title_zh: "不定积分", title_en: "Indef", attempts: 2, accuracy_pct: 60, avg_elapsed_sec: 18, mastery_ratio: 0.3 },
          { domain_id: "D4", title_zh: "定积分", title_en: "Def", attempts: 1, accuracy_pct: 90, avg_elapsed_sec: 10, mastery_ratio: 0.2 },
          { domain_id: "D5", title_zh: "多元微分", title_en: "MV", attempts: 1, accuracy_pct: 50, avg_elapsed_sec: 22, mastery_ratio: 0.1 },
          { domain_id: "D6", title_zh: "线代", title_en: "LinAlg", attempts: 1, accuracy_pct: 85, avg_elapsed_sec: 14, mastery_ratio: 0.2 },
          { domain_id: "D7", title_zh: "概率论与数理统计", title_en: "Prob", attempts: 0, accuracy_pct: 0, avg_elapsed_sec: null, mastery_ratio: 0.0 },
        ],
        top_slips: [
          {
            misconception_code: "uc_indef_const_c_missing",
            tag_zh: "不定积分漏写常数 +C",
            hit_count: 3,
            recommended_levels: [105, 108],
          },
        ],
        recommended_level_nos: [105, 108],
      }),
    );
    mocks.fetchAllProgress.mockResolvedValueOnce({ summaries: [] });

    const onSelectLevel = vi.fn();
    render(
      <CalcWeaknessRadar
        track="M1"
        workspaceId="*"
        onSelectLevel={onSelectLevel}
      />,
    );

    const svg = await screen.findByTestId("calc-radar-svg");
    expect(svg.querySelectorAll("polygon").length).toBeGreaterThanOrEqual(5);
    expect(svg.textContent).toContain("概率论与数理统计");
    expect(svg.textContent).not.toContain("…");

    fireEvent.click(screen.getByTestId("calc-radar-jump-105"));
    expect(onSelectLevel).toHaveBeenCalledWith(105);

    fireEvent.click(screen.getByTestId("calc-radar-dispatch-btn"));
    expect(await screen.findByTestId("calc-radar-dispatch-notice")).toBeInTheDocument();

    // Passing "*" workspaceId must normalize to undefined (never emit dt_workspace=*)
    mocks.apiFetch.mockResolvedValueOnce(mockJsonOk({ domains: [] }));
    await fetchCalcCurriculum("M1", "*");
    mocks.apiFetch.mockResolvedValueOnce(mockJsonOk({ total_minutes: 0 }));
    await fetchWeeklyFocusSummary({}, "*");
    for (const [calledUrl] of mocks.apiFetch.mock.calls) {
      expect(String(calledUrl)).not.toContain("dt_workspace=*");
      expect(String(calledUrl)).not.toContain("dt_workspace=%2A");
    }
  });

  it("5) SilentFocusTracker maps routes accurately, sends 30s heartbeats, caps audio ticks at 120s, and flushes keepalive on hide/suspend", async () => {
    expect(resolveFocusSurfaceFromRoute("/learning/reading", new URLSearchParams())).toBe("reading");
    expect(resolveFocusSurfaceFromRoute("/learning/mastery/p1/sessions", new URLSearchParams("stage=learn"))).toBe("whiteboard");
    expect(resolveFocusSurfaceFromRoute("/learning/mastery/p1/sessions", new URLSearchParams("stage=practice"))).toBe("step_scaffold");
    expect(resolveFocusSurfaceFromRoute("/learning/practice", new URLSearchParams("tab=calc300"))).toBe("calc_drill");
    expect(resolveFocusSurfaceFromRoute("/learning/practice", new URLSearchParams("tab=today"))).toBe("review_card");
    expect(resolveFocusSurfaceFromRoute("/learning/watching", new URLSearchParams())).toBe("whiteboard");
    expect(resolveFocusSurfaceFromRoute("/settings/general", new URLSearchParams())).toBeNull();

    vi.useFakeTimers();
    let bridgeListener: ((ev: { type: "power-suspend" | "power-resume" }) => void) | null = null;
    window.learningBrowser = {
      command: vi.fn(),
      onState: () => () => {},
      onEvent: (cb) => {
        bridgeListener = cb as typeof bridgeListener;
        return () => {
          bridgeListener = null;
        };
      },
    };

    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(mockJsonOk({ closed_count: 1, total_closed_sec: 30 }));
    mocks.apiFetch.mockResolvedValue(
      mockJsonOk({
        segment_id: "fsg_test_1",
        accepted_sec: 30,
        total_segment_sec: 30,
        truncated_reason: null,
      }),
    );

    mocks.pathname = "/learning/mastery/path_calc_1/sessions";
    mocks.search = "stage=learn&subject=u_calc";

    render(<SilentFocusTracker />);

    // Advance 30s -> heartbeat sent
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000);
    });
    expect(mocks.apiFetch).toHaveBeenCalledTimes(1);
    const hbBody = JSON.parse(String(mocks.apiFetch.mock.calls[0]?.[1]?.body));
    expect(hbBody.surface_kind).toBe("whiteboard");
    expect(hbBody.subject_id).toBe("u_calc");

    // Advance past 120s without human interaction; audio tick at 130s must be dropped
    await act(async () => {
      await vi.advanceTimersByTimeAsync(95_000);
    });
    // Human interaction ref is now > 120s stale; dispatch audio tick
    window.dispatchEvent(
      new CustomEvent("dt:learning-tick", {
        detail: { surface_kind: "whiteboard", active_source: "whiteboard_audio" },
      }),
    );

    // Advance past idle threshold (105s) -> no new heartbeat, idle flush runs
    const callsBeforeIdle = mocks.apiFetch.mock.calls.length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000);
    });
    expect(mocks.apiFetch.mock.calls.length).toBe(callsBeforeIdle);

    // Trigger power-suspend bridge event -> keepalive flush fires
    act(() => {
      bridgeListener?.({ type: "power-suspend" });
    });
    expect(
      mocks.apiFetch.mock.calls.some(([u, init]) => {
        const reqInit = init as RequestInit | undefined;
        return (
          String(u).includes("/api/focus-ledger/flush") &&
          reqInit?.keepalive === true &&
          reqInit?.method === "POST"
        );
      }),
    ).toBe(true);

    delete window.learningBrowser;
    fetchSpy.mockRestore();
  });

  it("6) WeeklyFocusSummaryCard renders weekly total, 7-day bars, and subject breakdown with zero FSRS/BKT/KC copy", async () => {
    mocks.apiFetch.mockResolvedValueOnce(
      mockJsonOk({
        week_start: "2026-12-07",
        week_end: "2026-12-13",
        timezone: "UTC",
        total_minutes: 95,
        prev_week_minutes: 80,
        delta_pct: 18.8,
        active_days: 4,
        subjects: [
          { subject_id: "u_calc", label_zh: "高等数学", minutes: 65, share_pct: 68.4 },
          { subject_id: "u_linalg", label_zh: "线性代数", minutes: 30, share_pct: 31.6 },
        ],
        daily_7d: [
          { date: "2026-12-07", weekday_index: 0, minutes: 25 },
          { date: "2026-12-08", weekday_index: 1, minutes: 30 },
          { date: "2026-12-09", weekday_index: 2, minutes: 0 },
          { date: "2026-12-10", weekday_index: 3, minutes: 20 },
          { date: "2026-12-11", weekday_index: 4, minutes: 20 },
          { date: "2026-12-12", weekday_index: 5, minutes: 0 },
          { date: "2026-12-13", weekday_index: 6, minutes: 0 },
        ],
        surfaces: [{ surface_kind: "whiteboard", minutes: 50 }],
      }),
    );

    const { container } = render(<WeeklyFocusSummaryCard />);
    expect(await screen.findByTestId("weekly-focus-total-minutes")).toHaveTextContent(
      "95",
    );
    expect(screen.getByTestId("weekly-focus-daily-bars")).toBeInTheDocument();
    expect(container.textContent).toContain("高等数学");
    expect(container.textContent).not.toMatch(/\b(FSRS|BKT|KC)\b/);
  });
});
