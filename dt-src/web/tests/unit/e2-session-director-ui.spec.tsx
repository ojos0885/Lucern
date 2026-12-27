import React from "react";
import {
  cleanup,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import {
  advanceDirectorItem,
  compressDirectorSession,
  getDirectorTodayPlan,
  injectExamRoiIntoPacing,
  startDirectorSession,
  wrapDirectorSessionEarly,
  type DirectorDailyPlanPayload,
  type DirectorTodayResponse,
  type InterventionDualChoicePrompt,
  type SessionRecap30sPayload,
} from "@/features/director/transport/director-api";
import { GuidedDailyDirectorCard } from "@/features/director/components/GuidedDailyDirectorCard";
import { DirectorSessionBar } from "@/features/director/components/DirectorSessionBar";
import { InterventionDualChoiceModal } from "@/features/director/components/InterventionDualChoiceModal";
import { SessionRecap30sModal } from "@/features/director/components/SessionRecap30sModal";
import { LearningCenterSchedulePanel } from "@/features/pedagogy/components/LearningCenterSchedulePanel";
import { ProgressRing } from "@/components/space/learning/ProgressRing";
import { StepScaffoldCard } from "@/components/space/learning/StepScaffoldCard";
import { WhiteboardLectureStage } from "@/features/whiteboard/components/WhiteboardLectureStage";
import { useMasteryStudySession } from "@/hooks/useMasteryStudySession";
import type { WeeklyPacingPlanV2Response } from "@/features/pedagogy/transport/knowledge-map-api";
import type {
  MasteryTopic,
  StepScaffoldSessionResponse,
  StepSubmitResponse,
} from "@/lib/learning-api";
import type { WhiteboardLessonDeck } from "@/features/whiteboard/transport/whiteboard-api";

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  fetchMasteryTopic: vi.fn(),
  fetchMasteryTopicSessions: vi.fn(),
  chatState: {
    messages: [] as unknown[],
    selectedBranches: {},
    isStreaming: false,
    sessionId: null as string | null,
    sessionKey: "draft_1",
    workspaceMode: "mastery_path",
    masteryPathId: "path_calc_01",
    masterySessionMode: "study",
    workspaceId: "ws_1",
    activeCapability: "",
    language: "zh",
    knowledgeBases: [],
  },
  newSession: vi.fn().mockReturnValue("draft_1"),
  configureSession: vi.fn(),
  loadSession: vi.fn().mockResolvedValue(undefined),
  showCachedSession: vi.fn().mockReturnValue(false),
  getGuidancePolicy: vi.fn(),
  revealWorkedExample: vi.fn(),
  fetchOfflineKcPack: vi.fn().mockResolvedValue(null),
  fetchWeeklyPacingPlanV2: vi.fn(),
  recomputeTopicPacingPlan: vi.fn(),
  toggleDailyTaskCheckin: vi.fn(),
  updateWeeklyPacingPreferencesV2: vi.fn(),
  fetchWhiteboardLessonDeck: vi.fn(),
  listWhiteboardHighlights: vi.fn().mockResolvedValue([]),
  fetchCoreMemoryCard: vi.fn().mockResolvedValue(null),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.routerPush, replace: mocks.routerReplace }),
  usePathname: () => "/learning/mastery/path_calc_01/sessions",
  useSearchParams: () => new URLSearchParams(),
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

vi.mock("@/lib/learning-api", async (orig) => {
  const actual = await orig<typeof import("@/lib/learning-api")>();
  return {
    ...actual,
    fetchMasteryTopic: (...args: unknown[]) => mocks.fetchMasteryTopic(...args),
    fetchMasteryTopicSessions: (...args: unknown[]) =>
      mocks.fetchMasteryTopicSessions(...args),
    fetchOfflineKcPack: (...args: unknown[]) => mocks.fetchOfflineKcPack(...args),
  };
});

vi.mock("@/hooks/useMasteryPathActivity", () => ({
  useMasteryPathActivity: () => ({ revision: 1, refresh: vi.fn() }),
}));

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: mocks.chatState,
    newSession: mocks.newSession,
    configureSession: mocks.configureSession,
    loadSession: mocks.loadSession,
    showCachedSession: mocks.showCachedSession,
  }),
}));

vi.mock("@/features/pedagogy/transport/guidance-policy-api", async (orig) => {
  const actual = await orig<
    typeof import("@/features/pedagogy/transport/guidance-policy-api")
  >();
  return {
    ...actual,
    getGuidancePolicy: (...args: unknown[]) => mocks.getGuidancePolicy(...args),
    revealWorkedExample: (...args: unknown[]) =>
      mocks.revealWorkedExample(...args),
  };
});

vi.mock("@/features/pedagogy/transport/knowledge-map-api", async (orig) => {
  const actual = await orig<
    typeof import("@/features/pedagogy/transport/knowledge-map-api")
  >();
  return {
    ...actual,
    fetchWeeklyPacingPlanV2: (...args: unknown[]) =>
      mocks.fetchWeeklyPacingPlanV2(...args),
    recomputeTopicPacingPlan: (...args: unknown[]) =>
      mocks.recomputeTopicPacingPlan(...args),
    toggleDailyTaskCheckin: (...args: unknown[]) =>
      mocks.toggleDailyTaskCheckin(...args),
    updateWeeklyPacingPreferencesV2: (...args: unknown[]) =>
      mocks.updateWeeklyPacingPreferencesV2(...args),
  };
});

vi.mock("@/features/whiteboard/transport/whiteboard-api", async (orig) => {
  const actual = await orig<
    typeof import("@/features/whiteboard/transport/whiteboard-api")
  >();
  return {
    ...actual,
    fetchWhiteboardLessonDeck: (...args: unknown[]) =>
      mocks.fetchWhiteboardLessonDeck(...args),
    listWhiteboardHighlights: (...args: unknown[]) =>
      mocks.listWhiteboardHighlights(...args),
    fetchCoreMemoryCard: (...args: unknown[]) =>
      mocks.fetchCoreMemoryCard(...args),
    saveWhiteboardHighlight: vi.fn().mockResolvedValue({ id: "hl_1" }),
    gradeWhiteboardQuickCheck: vi.fn(),
    askWhiteboardBtw: vi.fn(),
  };
});

vi.mock("@/shared/ui/InlineMathText", () => ({
  InlineMathText: ({ text }: { text: string }) => <span>{text}</span>,
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

function makeDirectorPlan(
  overrides: Partial<DirectorDailyPlanPayload> = {},
): DirectorDailyPlanPayload {
  return {
    director_session_id: "dir_sess_1",
    path_id: "path_calc_01",
    subject_id: "u_calc",
    iso_date: "2026-12-08",
    stage_phase: "synthesis_boss",
    days_to_exam: 14,
    cram_only: false,
    new_kc_quota: 2,
    desired_retention: 0.85,
    strategy: "probe_first",
    kaoyan_track: "M1",
    budget_minutes: 45,
    calibrated_multiplier: 1.12,
    calibration_sample_count: 6,
    status: "planned",
    compressed_from_minutes: null,
    compress_notice_zh: "",
    compress_notice_en: "",
    items: [
      {
        item_id: "it_1",
        order_index: 1,
        kc_id: "u_calc.d01.s01",
        boss_id: null,
        title_zh: "M0 分段函数热身",
        title_en: "M0 Piecewise Warmup",
        item_kind: "m0_warmup",
        stage: "practice",
        quadrant: "Q1_goldmine",
        roi_score: 0.92,
        est_minutes: 8,
        calibrated_minutes: 9,
        outcome: "pending",
        launch_href:
          "/learning/mastery/path_calc_01/sessions?kc=u_calc.d01.s01&stage=practice&director=dir_sess_1&item=it_1&step0=1",
      },
      {
        item_id: "it_2",
        order_index: 2,
        kc_id: "u_calc.u01.t02.s01",
        boss_id: null,
        title_zh: "洛必达法则适用边界",
        title_en: "L'Hopital Rule Boundaries",
        item_kind: "new_kc",
        stage: "learn",
        quadrant: "core_new",
        roi_score: 0.88,
        est_minutes: 15,
        calibrated_minutes: 16,
        outcome: "pending",
        launch_href:
          "/learning/mastery/path_calc_01/sessions?kc=u_calc.u01.t02.s01&stage=learn&director=dir_sess_1&item=it_2",
      },
      {
        item_id: "it_3",
        order_index: 3,
        kc_id: "u_calc.u02.t01.s02",
        boss_id: null,
        title_zh: "泰勒展开高阶余项",
        title_en: "Taylor Remainder Review",
        item_kind: "interleave_review",
        stage: "review",
        quadrant: "Q2_guard",
        roi_score: 0.81,
        est_minutes: 10,
        calibrated_minutes: 11,
        outcome: "pending",
        launch_href:
          "/learning/mastery/path_calc_01/sessions?kc=u_calc.u02.t01.s02&stage=review&director=dir_sess_1&item=it_3",
      },
      {
        item_id: "it_4",
        order_index: 4,
        kc_id: "u_calc.u03.boss01",
        boss_id: "boss_calc_u03",
        title_zh: "微分中值与极值综合大题",
        title_en: "MVT & Extrema Fusion Boss",
        item_kind: "boss_fusion",
        stage: "practice",
        quadrant: "Q1_goldmine",
        roi_score: 0.95,
        est_minutes: 12,
        calibrated_minutes: 13,
        outcome: "pending",
        launch_href:
          "/learning/mastery/path_calc_01/sessions?kc=u_calc.u03.boss01&stage=practice&director=dir_sess_1&item=it_4&boss=boss_calc_u03",
      },
    ],
    ...overrides,
  };
}

function makeWeeklyPlan(
  overrides: Partial<WeeklyPacingPlanV2Response> = {},
): WeeklyPacingPlanV2Response {
  return {
    path_id: "path_calc_01",
    subject_id: "u_calc",
    week_start: "2026-12-08",
    study_goal: "exam_sprint",
    weekly_minutes_budget: 300,
    study_days_per_week: 6,
    daily_budget_minutes: 50,
    target_exam_date: "2026-12-22",
    current_school_unit_id: "u01",
    active_unfolded_tiers: ["A", "B"],
    overdue_cap_applied: false,
    deferred_overdue_count: 0,
    deferred_c_tier_kcs: [],
    burnout_rescheduled: false,
    burnout_notice_zh: "",
    burnout_notice_en: "",
    kaoyan_track: "M1",
    days: [
      {
        day_index: 1,
        iso_date: "2026-12-08",
        weekday_slot: "tue",
        is_today: true,
        budget_minutes: 50,
        buckets: {},
        m0_patch_kcs: [],
        new_lesson_kcs: ["u_calc.u01.t02.s01"],
        interleave_review_kcs: [],
        delayed_recall_kcs: [],
        unit_checkpoint_id: null,
        why_scheduled_zh: "高频优先",
        why_scheduled_en: "High ROI first",
        tasks: [],
      },
    ],
    ...overrides,
  };
}

function makeScaffoldSession(
  overrides: Partial<StepScaffoldSessionResponse> = {},
): StepScaffoldSessionResponse {
  return {
    session_id: "step_dir_1",
    path_id: "path_calc_01",
    problem_id: "prob_1",
    atlas_kc_id: "u_calc.d01.s01",
    subject_id: "u_calc",
    unit_id: "d01",
    kc_name_zh: "极限保号性与夹逼定理",
    mode: "L1",
    phase: "p4_l1_scaffold",
    discipline_family: "math",
    mastery_tier: "unseen",
    stem_zh: "求当 $x \\to 0$ 时极限 $\\lim \\frac{\\sin x}{x}$。",
    stem_en: "Evaluate limit as x approaches 0.",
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
        kc_id: "u_calc.d01.s01",
        prompt_zh: "请输入极限值：",
        prompt_en: "Enter the limit value:",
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
    visualizer_engine: "none",
    visualizer_template_id: "",
    ...overrides,
  };
}

function mockJsonOk(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as Response;
}

beforeAll(() => {
  initI18n("zh");
});

beforeEach(() => {
  vi.clearAllMocks();
  mocks.chatState.sessionId = null;
  mocks.chatState.masteryPathId = "path_calc_01";
  mocks.getGuidancePolicy.mockResolvedValue({
    chat_default_mode: "guided_flexible",
    practice_default_mode: "guided_flexible",
    strict_lock_enabled: false,
    strict_lock_has_pin: false,
    pin_locked_until: null,
    updated_at: 100,
  });
});

afterEach(() => {
  cleanup();
});

describe("E2 T3: Director Transport, UI Suite, D-18 Handoff & ProgressRing", () => {
  it("1) director-api wraps all 6 backend endpoints and handles 404 gracefully", async () => {
    const plan = makeDirectorPlan();
    mocks.apiFetch
      .mockResolvedValueOnce(
        mockJsonOk({ has_plan: true, path_id: "path_calc_01", plan }),
      )
      .mockResolvedValueOnce(mockJsonOk({}, 404))
      .mockResolvedValueOnce(mockJsonOk({ ...plan, status: "active" }))
      .mockResolvedValueOnce(
        mockJsonOk({
          plan: { ...plan, status: "active" },
          next_item: plan.items[1],
          session_completed: false,
          recap_30s: null,
        }),
      )
      .mockResolvedValueOnce(
        mockJsonOk({
          plan: { ...plan, status: "compressed" },
          kept_item_ids: ["it_1"],
          deferred_item_ids: ["it_2", "it_3", "it_4"],
          rescheduled_spread_days: 3,
          compute_ms: 4.2,
          notice_zh: "已温和顺延 3 项到未来 3 个学习日",
          notice_en: "Gently deferred 3 items over 3 study days",
        }),
      )
      .mockResolvedValueOnce(
        mockJsonOk({
          plan: { ...plan, status: "wrapped_early" },
          recap_30s: {
            completed_count: 1,
            skipped_count: 0,
            deferred_count: 3,
            total_active_minutes: 8,
            mastered_kcs: ["u_calc.d01.s01"],
            deferred_kcs: ["u_calc.u01.t02.s01"],
            summary_zh: "已完成 1 幕热身。",
            summary_en: "Completed 1 warmup.",
            next_step_href: "/learning/practice",
          },
        }),
      )
      .mockResolvedValueOnce(mockJsonOk(makeWeeklyPlan()));

    const today = await getDirectorTodayPlan({
      pathId: "path_calc_01",
      language: "zh",
    });
    expect(today.has_plan).toBe(true);
    expect(String(mocks.apiFetch.mock.calls[0]?.[0])).toContain(
      "/api/mastery-paths/director/today",
    );

    const missing = await getDirectorTodayPlan({ pathId: "missing_path" });
    expect(missing).toEqual({
      has_plan: false,
      path_id: "missing_path",
      plan: null,
    });

    await startDirectorSession("dir_sess_1", { item_id: "it_1" });
    expect(String(mocks.apiFetch.mock.calls[2]?.[0])).toContain(
      "/api/mastery-paths/director/sessions/dir_sess_1/start",
    );

    const adv = await advanceDirectorItem("dir_sess_1", {
      item_id: "it_1",
      outcome: "completed",
      actual_active_sec: 180,
    });
    expect(adv.next_item?.item_id).toBe("it_2");

    const comp = await compressDirectorSession("dir_sess_1", {
      target_minutes: 10,
      language: "zh",
    });
    expect(comp.rescheduled_spread_days).toBe(3);

    const wrap = await wrapDirectorSessionEarly("dir_sess_1", {
      actual_active_sec: 480,
      language: "zh",
    });
    expect(wrap.recap_30s.completed_count).toBe(1);

    const injected = await injectExamRoiIntoPacing("path_calc_01", {
      target_exam_date: "2026-12-22",
    });
    expect(injected.path_id).toBe("path_calc_01");
    expect(String(mocks.apiFetch.mock.calls[6]?.[0])).toContain(
      "/api/mastery-paths/topics/path_calc_01/pacing/inject-exam-roi",
    );
  });

  it("2) GuidedDailyDirectorCard returns null on empty/404 and renders 4-act rhythm + [只剩 10 分钟] compression", async () => {
    const emptyRes: DirectorTodayResponse = {
      has_plan: false,
      path_id: "",
      plan: null,
    };
    mocks.apiFetch.mockResolvedValueOnce(mockJsonOk(emptyRes));

    const { container, unmount } = render(<GuidedDailyDirectorCard />);
    await waitFor(() => {
      expect(mocks.apiFetch).toHaveBeenCalledTimes(1);
    });
    expect(container.firstChild).toBeNull();
    unmount();

    const plan = makeDirectorPlan();
    const compressedPlan = makeDirectorPlan({
      status: "compressed",
      budget_minutes: 10,
      compressed_from_minutes: 45,
      items: [
        plan.items[0],
        { ...plan.items[1], outcome: "deferred" },
        { ...plan.items[2], outcome: "deferred" },
        { ...plan.items[3], outcome: "deferred" },
      ],
    });
    const onPlanUpdated = vi.fn();

    mocks.apiFetch
      .mockResolvedValueOnce(
        mockJsonOk({ has_plan: true, path_id: "path_calc_01", plan }),
      )
      .mockResolvedValueOnce(
        mockJsonOk({
          plan: compressedPlan,
          kept_item_ids: ["it_1"],
          deferred_item_ids: ["it_2", "it_3", "it_4"],
          rescheduled_spread_days: 3,
          compute_ms: 3.1,
          notice_zh: "已保留最高收益 1 幕，其余 3 项温和顺延至未来 3 个学习日。",
          notice_en: "Kept 1 top ROI item; deferred 3 items over 3 days.",
        }),
      );

    render(
      <GuidedDailyDirectorCard
        pathId="path_calc_01"
        onPlanUpdated={onPlanUpdated}
      />,
    );

    const launchLink = await screen.findByTestId("director-primary-launch-link");
    const href = launchLink.getAttribute("href") ?? "";
    expect(href).toContain("/learning/mastery/path_calc_01/sessions?");
    expect(href).toContain("director=dir_sess_1");
    expect(href).toContain("item=it_1");
    expect(href).not.toContain("/sessions/new");

    const rhythmStrip = screen.getByTestId("director-rhythm-strip");
    expect(rhythmStrip.querySelectorAll("a").length).toBe(4);

    fireEvent.click(screen.getByTestId("director-compress-10m-btn"));
    const notice = await screen.findByTestId("director-compress-notice");
    expect(notice.textContent).toContain("温和顺延");
    expect(onPlanUpdated).toHaveBeenCalledTimes(1);
  });

  it("3) LearningCenterSchedulePanel lazy-mounts GuidedDailyDirectorCard and triggers 按考情 ROI 重排", async () => {
    const initialPlan = makeWeeklyPlan();
    const updatedPlan = makeWeeklyPlan({ burnout_notice_zh: "已按考情 ROI 重排" });
    mocks.apiFetch
      .mockResolvedValueOnce(
        mockJsonOk({
          has_plan: true,
          path_id: "path_calc_01",
          plan: makeDirectorPlan(),
        }),
      )
      .mockResolvedValueOnce(mockJsonOk(updatedPlan));

    const onPlanChange = vi.fn();
    render(
      <LearningCenterSchedulePanel
        pathId="path_calc_01"
        initialPlan={initialPlan}
        onPlanChange={onPlanChange}
      />,
    );

    await screen.findByTestId("guided-daily-director-card");
    const roiBtn = screen.getByTestId("schedule-inject-exam-roi-btn");
    fireEvent.click(roiBtn);

    await waitFor(() => {
      expect(onPlanChange).toHaveBeenCalledWith(updatedPlan);
    });
  });

  it("4) D-18 useMasteryStudySession preserves kc, stage, director, item, boss, step0 across draft-to-persisted router.replace", async () => {
    const topic: MasteryTopic = {
      path_id: "path_calc_01",
      name: "考研高数",
      content_workspace_id: "ws_1",
      metadata: {
        path_id: "path_calc_01",
        goal: "考研高数",
        description: "",
        emoji: "",
        map_seed: 1,
        status: "active",
        created_at: 100,
        updated_at: 100,
      },
      sources: [],
      path_revision: 1,
      learner_profile: null,
      session_count: 0,
      map: {
        name: "考研高数",
        counts: { mastered: 0, learning: 1, new: 1, total: 2 },
        due_reviews: 0,
        complete: false,
        modules: [],
      },
      next: {
        action: "study",
        knowledge_point_id: "u_calc.d01.s01",
        knowledge_point_name: "极限",
        knowledge_point_type: "concept",
        status: "learning",
        gate: "quantitative",
        mastery: 0.2,
        threshold: 0.85,
        reason: "",
        forgetting_risk: 0.1,
        pending_prompt: "",
        session_id: "",
      },
      reviews: [],
      updated_at: 100,
    };
    mocks.fetchMasteryTopic.mockResolvedValue(topic);

    window.history.replaceState(
      null,
      "",
      "/learning/mastery/path_calc_01/sessions?kc=u_calc.d01.s01&stage=practice&director=dir_sess_1&item=it_1&boss=boss_1&step0=1",
    );

    const { rerender } = renderHook(() =>
      useMasteryStudySession("path_calc_01", undefined, "course_99", "study"),
    );

    await waitFor(() => {
      expect(mocks.newSession).toHaveBeenCalled();
    });

    mocks.chatState.sessionId = "sess_persisted_42";
    rerender();

    await waitFor(() => {
      expect(window.location.pathname).toBe(
        "/learning/mastery/path_calc_01/sessions/sess_persisted_42",
      );
    });
    expect(mocks.routerReplace).not.toHaveBeenCalled();
    const replacedUrl = window.location.href;
    expect(replacedUrl).toContain(
      "/learning/mastery/path_calc_01/sessions/sess_persisted_42",
    );
    expect(replacedUrl).not.toContain("/sessions/new");
    const parsed = new URL(replacedUrl, "http://localhost");
    expect(parsed.searchParams.get("course")).toBe("course_99");
    expect(parsed.searchParams.get("kc")).toBe("u_calc.d01.s01");
    expect(parsed.searchParams.get("stage")).toBe("practice");
    expect(parsed.searchParams.get("director")).toBe("dir_sess_1");
    expect(parsed.searchParams.get("item")).toBe("it_1");
    expect(parsed.searchParams.get("boss")).toBe("boss_1");
    expect(parsed.searchParams.get("step0")).toBe("1");
  });

  it("5) DirectorSessionBar advances items and triggers SessionRecap30sModal on completion/wrap-early", async () => {
    const plan = makeDirectorPlan({ status: "active" });
    const recap: SessionRecap30sPayload = {
      completed_count: 1,
      skipped_count: 0,
      deferred_count: 3,
      total_active_minutes: 12,
      mastered_kcs: ["u_calc.d01.s01"],
      deferred_kcs: ["u_calc.u01.t02.s01"],
      summary_zh: "今天已完成 1 幕核心节点，其余已顺延。",
      summary_en: "Completed 1 act today; remaining deferred.",
      next_step_href: "/learning/practice",
    };

    mocks.apiFetch
      .mockResolvedValueOnce(
        mockJsonOk({ has_plan: true, path_id: "path_calc_01", plan }),
      )
      .mockResolvedValueOnce(
        mockJsonOk({
          plan: { ...plan, status: "wrapped_early" },
          recap_30s: recap,
        }),
      );

    function Harness() {
      const [modalRecap, setModalRecap] =
        React.useState<SessionRecap30sPayload | null>(null);
      return (
        <>
          <DirectorSessionBar
            pathId="path_calc_01"
            directorSessionId="dir_sess_1"
            directorItemId="it_1"
            onRecapReady={setModalRecap}
          />
          <SessionRecap30sModal
            open={Boolean(modalRecap)}
            recap={modalRecap}
            onClose={() => setModalRecap(null)}
          />
        </>
      );
    }

    render(<Harness />);
    await screen.findByTestId("director-session-bar");
    fireEvent.click(screen.getByTestId("director-bar-wrap-early-btn"));

    const modal = await screen.findByTestId("session-recap-30s-modal");
    expect(modal.textContent).toContain("今天已完成 1 幕核心节点");
    expect(
      screen.getByTestId("director-recap-next-link").getAttribute("href"),
    ).toContain("/learning/practice");
  });

  it("6) StepScaffoldCard opens InterventionDualChoiceModal on 2-miss prompt and enforces strict lock", async () => {
    const lockedPrompt: InterventionDualChoicePrompt = {
      consecutive_misses: 2,
      kc_id: "u_calc.d01.s01",
      worked_demo_locked: true,
      requires_pin: true,
      mutates_verified_mastered: false,
      detour_available: true,
      detour_kc_id: "h_math.fn.piecewise",
      detour_m0_pack_id: "m0.u_calc.01_piecewise_sgn_floor",
      options: [
        { id: "worked_demo", enabled: false, requires_pin: true },
        {
          id: "detour_1hop",
          enabled: true,
          kc_id: "h_math.fn.piecewise",
          m0_pack_id: "m0.u_calc.01_piecewise_sgn_floor",
        },
      ],
    };

    const onSubmitStep = vi.fn().mockResolvedValue({
      session_id: "step_dir_1",
      step_id: "s1",
      step_index: 1,
      is_correct: false,
      sub_scaffold_correct: null,
      hint_level_used: 0,
      misconception_code: "calc_limit_trap",
      misconception_tag_zh: "符号错误",
      bridge_zh: "先回顾分段点。",
      bridge_en: "Check piecewise point.",
      feedback_zh: "再检查一下。",
      feedback_en: "Check again.",
      grading_tier: "symbolic",
      next_step_index: 0,
      session_completed: false,
      independent_pass: false,
      mastery_updated: false,
      mastery_tier: "unseen",
      verified_attempts_incremented: false,
      phase: "p4_l1_scaffold",
      rollback_target_phase: "",
      rollback_step_index: null,
      confidence: null,
      cbm_quadrant: "",
      intervention_prompt: lockedPrompt,
    } as StepSubmitResponse & {
      intervention_prompt: InterventionDualChoicePrompt;
    });
    const onContinueNextPoint = vi.fn();

    render(
      <StepScaffoldCard
        pathId="path_calc_01"
        session={makeScaffoldSession()}
        onSubmitStep={onSubmitStep}
        onContinueNextPoint={onContinueNextPoint}
      />,
    );

    const input = screen.getByTestId("step-answer-input");
    fireEvent.change(input, { target: { value: "0" } });
    fireEvent.click(screen.getByTestId("step-submit-btn"));

    await screen.findByTestId("intervention-dual-choice-modal");
    const workedBtn = screen.getByTestId(
      "intervention-worked-demo-btn",
    ) as HTMLButtonElement;
    expect(workedBtn.disabled).toBe(true);
    expect(screen.getByTestId("intervention-strict-lock-hint")).toBeTruthy();
    expect(mocks.revealWorkedExample).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("intervention-detour-btn"));
    expect(onContinueNextPoint).toHaveBeenCalledWith("h_math.fn.piecewise");
  });

  it("7) InterventionDualChoiceModal unlocks worked_demo when strict_lock is off", () => {
    const unlockedPrompt: InterventionDualChoicePrompt = {
      consecutive_misses: 2,
      kc_id: "u_calc.d01.s01",
      worked_demo_locked: false,
      requires_pin: false,
      mutates_verified_mastered: false,
      detour_available: false,
      options: [{ id: "worked_demo", enabled: true, requires_pin: false }],
    };
    const onChooseWorkedDemo = vi.fn();
    render(
      <InterventionDualChoiceModal
        open
        prompt={unlockedPrompt}
        onClose={vi.fn()}
        onChooseWorkedDemo={onChooseWorkedDemo}
        onChooseDetour={vi.fn()}
      />,
    );

    const workedBtn = screen.getByTestId(
      "intervention-worked-demo-btn",
    ) as HTMLButtonElement;
    expect(workedBtn.disabled).toBe(false);
    fireEvent.click(workedBtn);
    expect(onChooseWorkedDemo).toHaveBeenCalledTimes(1);
  });

  it("8) ProgressRing hides inner label below 30px and WhiteboardLectureStage renders external wb-mono-num %", async () => {
    const { container: smallContainer } = render(
      <ProgressRing value={0.85} size={18} stroke={2} showLabel />,
    );
    expect(smallContainer.textContent).toBe("");

    const { container: heroContainer } = render(
      <ProgressRing value={0.85} size={52} stroke={3} showLabel />,
    );
    expect(heroContainer.textContent).toContain("85%");
    expect(heroContainer.innerHTML).not.toContain("text-[11px]");
    expect(heroContainer.innerHTML).not.toContain("text-[7px]");

    const deck: WhiteboardLessonDeck = {
      schema_version: 1,
      deck_id: "deck_prog_1",
      path_id: "path_j_math",
      kp_id: "j_math.u01.t02",
      subject_id: "j_math",
      source_mode: "offline_s2d_a3",
      total_frames: 1,
      estimated_minutes: 3,
      persistent_visual: null,
      feynman_intuition_zh: "核心要点",
      suggested_questions_zh: [],
      frames: [
        {
          frame_id: "f1",
          frame_index: 1,
          lesson_phase: "p1_hook",
          keypoint_zh: "核心概念",
          blocks: [
            {
              id: "b1",
              kind: "board_markdown",
              markdown: "例题讲解",
            },
          ],
          narration: {
            tts_fallback_mode: "silent_timer",
            spoken_narration_zh: "看这里。",
            duration_ms: 2000,
            captions: [],
          },
        },
      ],
    };
    mocks.fetchWhiteboardLessonDeck.mockResolvedValueOnce(deck);

    const { container: wbContainer } = render(
      <WhiteboardLectureStage
        pathId="path_j_math"
        kpId="j_math.u01.t02"
        kpTitle="有理数"
        subjectId="j_math"
      />,
    );

    await waitFor(() => {
      const monoSpans = wbContainer.querySelectorAll(".wb-mono-num");
      const texts = Array.from(monoSpans).map((el) => el.textContent);
      expect(texts.some((txt) => txt?.includes("0%") || txt?.includes("100%"))).toBe(
        true,
      );
    });
  });
});
