import { useEffect } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import {
  encodeReviewScopeToSearchParams,
  parseReviewScopeFromSearchParams,
} from "@/features/review/model/review-scope";
import { ReviewWorkbenchShell } from "@/features/review/components/ReviewWorkbenchShell";
import { ReviewSubjectDiagnosisPanel } from "@/features/review/components/ReviewSubjectDiagnosisPanel";
import { PracticeHistoryTimeline } from "@/features/review/components/PracticeHistoryTimeline";
import { QuestionAttemptDrawer } from "@/features/review/components/QuestionAttemptDrawer";
import { PracticeRoundRecap } from "@/components/learning/practice/session/PracticeRoundRecap";
import { PracticeCompletion } from "@/components/learning/practice/session/PracticeCompletion";
import QuestionBankSection from "@/components/space/question-bank/QuestionBankSection";
import { usePracticeTurn } from "@/components/learning/practice/session/usePracticeTurn";
import * as practiceApi from "@/lib/practice-api";
import * as closedLoopApi from "@/lib/closed-loop-api";
import * as notebookApi from "@/lib/notebook-api";
import * as workbenchApi from "@/features/review/transport/review-workbench-api";
import type { RoundRecap } from "@/lib/feedback-experience";

const mockReplace = vi.fn();
const mockPush = vi.fn();
let mockSearchString = "";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: mockReplace, push: mockPush }),
  usePathname: () => "/learning/practice",
  useSearchParams: () => new URLSearchParams(mockSearchString),
}));

vi.mock("@/hooks/useChatWorkspaces", () => ({
  useChatWorkspaces: () => ({ workspaces: [] }),
}));

vi.mock("@/components/learning/LibraryWorkspace", () => ({
  useLearningCreation: () => ({ begin: vi.fn(), dialog: null }),
}));

vi.mock("@/components/learning/create-request", () => ({
  useCreateRequest: () => {},
}));

vi.mock("@/lib/courses-api", () => ({
  listCourses: vi.fn().mockResolvedValue([{ id: "c_phys", name: "Physics 101" }]),
}));

vi.mock("@/lib/notebook-api", () => ({
  listNotebookEntries: vi.fn().mockResolvedValue({ items: [], total: 0 }),
  listCategories: vi.fn().mockResolvedValue([]),
  getQuestionBankStats: vi.fn().mockResolvedValue({
    total: 0,
    wrong: 0,
    unresolved: 0,
    bookmarked: 0,
    uncategorized: 0,
  }),
  listQuestionBankMaterials: vi.fn().mockResolvedValue([]),
  getEntryLinks: vi.fn().mockResolvedValue({}),
  updateNotebookEntry: vi.fn().mockResolvedValue(undefined),
}));

vi.mock("@/lib/practice-api", async (original) => ({
  ...(await original<typeof practiceApi>()),
  getPracticeSummary: vi.fn(),
  getUnifiedTodayQueue: vi.fn(),
  getPracticeQueue: vi.fn(),
  prepareDailySession: vi.fn(),
  getPracticeQuestion: vi.fn(),
  savePracticeReview: vi.fn(),
  listPracticeAppeals: vi.fn().mockResolvedValue([]),
  requestIsomorphicVariant: vi.fn().mockResolvedValue({ question: "Variant $x^2=4$" }),
  suspendPracticeCard: vi.fn().mockResolvedValue({ entry_id: 10, suspended: true }),
  getEvidenceGroups: vi.fn().mockResolvedValue({
    group_by: "chapter",
    total: 0,
    denominator: 0,
    counts: {},
    rates: {},
    groups: [],
  }),
  getEvidenceBatch: vi.fn().mockResolvedValue({ items: [] }),
}));

vi.mock("@/lib/closed-loop-api", async (original) => ({
  ...(await original<typeof closedLoopApi>()),
  fetchStagedCards: vi.fn().mockResolvedValue({
    items: [],
    pending_count: 0,
    auto_enqueued_items: [],
    auto_enqueued_count: 0,
    acceptance_rate_pct: null,
  }),
  fetchReviewReminderPrefs: vi.fn().mockResolvedValue({
    enabled: false,
    reminder_time: "20:00",
    asked_once: true,
    timezone: "UTC",
    calendar_event_id: "",
    updated_at: 1,
  }),
  fetchKcRegistry: vi.fn().mockResolvedValue({
    kcs: [],
    coverage: { total_entries: 0, tagged_entries: 0, untagged_entries: 0, coverage_pct: 100 },
  }),
}));

vi.mock("@/features/review/transport/review-workbench-api", async (original) => ({
  ...(await original<typeof workbenchApi>()),
  getWorkbenchBootstrap: vi.fn(),
  getSubjectsOverview: vi.fn(),
  getSubjectDiagnosis: vi.fn(),
  launchPrereqDetour: vi.fn(),
  getPracticeHistory: vi.fn(),
  getQuestionAttemptArchive: vi.fn(),
  prepareScopedDailySession: vi.fn(),
  getScopedPracticeSummary: vi.fn(),
  listScopedNotebookEntries: vi.fn().mockResolvedValue({ items: [], total: 0 }),
  getScopedQuestionBankStats: vi.fn().mockResolvedValue({
    total: 0,
    wrong: 0,
    unresolved: 0,
    bookmarked: 0,
    uncategorized: 0,
  }),
  updateEntryKcAndTaxonomy: vi.fn(),
}));

const MOCK_OVERVIEW: workbenchApi.SubjectsOverviewResponse = {
  timezone: "UTC",
  total_cards: 24,
  total_due: 7,
  total_overdue: 2,
  uncategorized_count: 3,
  backfill_pending: false,
  unavailable_workspaces: [],
  stem_groups: {
    junior_high: [
      {
        subject_id: "j_math",
        grade_band: "junior_high",
        track: "stem",
        name: "Junior Math",
        activated: false,
        linked_path_id: "",
        content_workspace_id: "",
        total_kcs: 40,
        covered_kcs: 0,
        total_cards: 0,
        due_count: 0,
        overdue_count: 0,
        unresolved_mistakes: 0,
        leech_count: 0,
        avg_mastery_pct: null,
        avg_retrievability_pct: null,
        modules: [],
      },
    ],
    high_school: [
      {
        subject_id: "h_phys",
        grade_band: "high_school",
        track: "stem",
        name: "High School Physics",
        activated: true,
        linked_path_id: "path_h_phys",
        content_workspace_id: "",
        total_kcs: 30,
        covered_kcs: 12,
        total_cards: 18,
        due_count: 5,
        overdue_count: 1,
        unresolved_mistakes: 4,
        leech_count: 1,
        avg_mastery_pct: 68,
        avg_retrievability_pct: 84,
        modules: [
          {
            module_id: "h_phys.m3",
            name: "Electromagnetism",
            order: 3,
            total_kcs: 8,
            covered_kcs: 5,
            total_cards: 9,
            due_count: 3,
            overdue_count: 1,
            avg_mastery_pct: 62,
            avg_retrievability_pct: 80,
          },
        ],
      },
    ],
    university: [],
  },
  custom_subjects: [
    {
      subject_id: "course:c_phys",
      grade_band: "custom",
      track: "course",
      name: "Physics 101",
      activated: true,
      linked_path_id: "",
      content_workspace_id: "",
      total_kcs: 4,
      covered_kcs: 2,
      total_cards: 6,
      due_count: 2,
      overdue_count: 0,
      unresolved_mistakes: 1,
      leech_count: 0,
      avg_mastery_pct: 75,
      avg_retrievability_pct: 88,
      modules: [],
    },
  ],
};

initI18n("en");

beforeEach(() => {
  vi.clearAllMocks();
  mockSearchString = "";
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.mocked(practiceApi.getPracticeSummary).mockResolvedValue({
    total: 24,
    mistakes: 5,
    due: 7,
    overdue: 2,
    reviewed_today: 3,
    next_due_at: null,
    day_end: 100,
    timezone: "UTC",
    daily_budget: 20,
    avg_retrievability: 0.85,
    projected_retrievability: 0.91,
  });
  vi.mocked(practiceApi.getUnifiedTodayQueue).mockResolvedValue({
    total_due: 7,
    daily_budget: 20,
    estimated_minutes: 8,
    breakdown: { practice: 7, mastery: 0, sprint: 0 },
    items: [],
    kc_mastery_summary: [],
  });
  vi.mocked(workbenchApi.getWorkbenchBootstrap).mockRejectedValue({ status: 404 });
  vi.mocked(workbenchApi.getSubjectsOverview).mockResolvedValue(MOCK_OVERVIEW);
  vi.mocked(workbenchApi.getScopedPracticeSummary).mockResolvedValue({
    total: 18,
    mistakes: 4,
    due: 5,
    overdue: 1,
    reviewed_today: 2,
    next_due_at: null,
    day_end: 100,
    timezone: "UTC",
    daily_budget: 20,
  });
  vi.mocked(workbenchApi.getSubjectDiagnosis).mockResolvedValue({
    subject_id: "h_phys",
    subject_name: "High School Physics",
    grade_band: "high_school",
    days: 30,
    kpis: {
      covered_kcs: 12,
      total_kcs: 30,
      avg_mastery_pct: 68,
      avg_r_pct: 84,
      independent_accuracy_pct: 72,
      independent_graded: 18,
      due_count: 5,
      unresolved_mistakes: 4,
      leech_count: 1,
    },
    modules: [
      {
        module_id: "h_phys.m3",
        name: "Electromagnetism",
        order: 3,
        total_kcs: 8,
        covered_kcs: 5,
        avg_mastery_pct: 62,
        due_count: 3,
        unresolved_mistakes: 2,
        evidence_counts: { independent: 4, pending: 1, hinted: 2, revealed: 1, unmastered: 1 },
        kcs: [
          {
            kc_id: "h_phys.m3.k2",
            name: "Lorentz Force",
            module_id: "h_phys.m3",
            bkt_p_known: 0.52,
            retrievability: 0.74,
            epistemic_tier: "misconception_active",
            card_count: 4,
            due_count: 2,
            unresolved_mistakes: 2,
            verified_attempts: 3,
            roi_score: 0.85,
            fire_implicit_credited: true,
            fire_last_credited_at: 1700000000,
            fire_consecutive_implicit: 2,
          },
        ],
      },
    ],
    top_misconceptions: [
      {
        code: "hp_lorentz_sign",
        tag: "Right-hand rule reversed",
        bridge: "Use $\\vec{F} = q\\vec{v} \\times \\vec{B}$ for positive $q$",
        hit_count: 4,
        last_hit_at: 1700000000,
        prerequisite_atlas_id: "h_math.m5.k1",
        sample_entry_ids: [42],
      },
    ],
    prereq_root_causes: [
      {
        weak_kc_id: "h_phys.m3.k2",
        weak_kc_name: "Lorentz Force",
        weak_module_id: "h_phys.m3",
        prereq_kc_id: "h_math.m5.k1",
        prereq_kc_name: "Vector Cross Product",
        prereq_subject_id: "h_math",
        prereq_subject_name: "High School Math",
        hop_depth: 1,
        prereq_mastery_pct: 48,
        trigger_misconception_code: "hp_lorentz_sign",
        recommended_detour_path_id: "path_h_math",
      },
    ],
  });
  vi.mocked(workbenchApi.getPracticeHistory).mockResolvedValue({
    items: [
      {
        attempt_key: "ev_101",
        entry_id: 42,
        request_id: "req_101",
        session_run_id: "run_abc",
        occurred_at: 1700000000,
        subject_id: "h_phys",
        subject_name: "High School Physics",
        module_id: "h_phys.m3",
        module_name: "Electromagnetism",
        kc_id: "h_phys.m3.k2",
        kc_label: "Lorentz Force",
        question_preview: "Find force on charge $q$ in $\\vec{B}$",
        user_answer_preview: "$qvB$",
        verdict_badge: "Wrong",
        rating: "again",
        is_correct: false,
        hint_level_used: 0,
        answer_revealed: false,
        is_cram: false,
        has_open_appeal: false,
        misconception_code: "hp_lorentz_sign",
        misconception_tag: "Right-hand rule reversed",
        response_time_ms: 14000,
        source: "practice",
        has_handwriting: true,
        has_step_audit: true,
        content_workspace_id: "",
        content_workspace_name: "",
      },
    ],
    session_runs: [
      {
        session_run_id: "run_abc",
        started_at: 1700000000,
        ended_at: 1700000300,
        subject_summary: "High School Physics",
        attempt_count: 3,
        correct_count: 2,
        accuracy_pct: 67,
        total_duration_ms: 45000,
        mistake_entry_ids: [42],
      },
    ],
    next_cursor: null,
    has_more: false,
    unavailable_workspaces: [],
  });
  vi.mocked(workbenchApi.getQuestionAttemptArchive).mockResolvedValue({
    entry: {
      id: 42,
      question: "Find force on charge $q$ in $\\vec{B}$",
      question_type: "short_answer",
      options: {},
      correct_answer: "$q\\vec{v} \\times \\vec{B}$",
      explanation: "Apply Lorentz law.",
      grade_band: "high_school",
      subject_id: "h_phys",
      subject_name: "High School Physics",
      module_id: "h_phys.m3",
      module_name: "Electromagnetism",
      knowledge_point_id: "h_phys.m3.k2",
      kc_label: "Lorentz Force",
    },
    review_state: {
      stability: 3.2,
      difficulty: 5.1,
      retrievability: 0.74,
      due_at: 1700100000,
      lapses: 2,
      review_count: 4,
      suspended: false,
      fire_implicit_credited: true,
      fire_consecutive_implicit: 2,
    },
    attempts: [
      {
        attempt_key: "ev_101",
        request_id: "req_101",
        session_run_id: "run_abc",
        occurred_at: 1700000000,
        user_answer: "$qvB$",
        rating: "again",
        is_correct: false,
        hint_level_used: 0,
        answer_revealed: false,
        is_cram: false,
        confidence: "certain",
        cbm_quadrant: "hypercorrection",
        misconception_code: "hp_lorentz_sign",
        misconception_tag: "Right-hand rule reversed",
        misconception_bridge: "Flip sign for negative $q$",
        response_time_ms: 14000,
        grading_mode: "sympy",
        score_earned: 0,
        score_max: 2,
        feedback_summary: "Direction reversed on step 2.",
        transcribed_steps: ["F = q v B", "Direction = -z"],
        step_verdicts: [
          { index: 1, text: "$F = qvB$", status: "valid" },
          { index: 2, text: "Direction is $-z$", status: "error", hint: "Check cross product" },
        ],
        earliest_error_step: 2,
        rubric_items: [{ criterion: "Magnitude", points: 1, earned: 1, hit: true }],
        scratchpad_image_urls: [],
      },
    ],
    transfer_challenges: [],
  });
});

afterEach(() => {
  cleanup();
});

describe("M8-Review Workbench Frontend", () => {
  it("encodes and parses URL ReviewScope with legacy ?course and ?run fallbacks", () => {
    const courseParsed = parseReviewScopeFromSearchParams(new URLSearchParams("course=c_phys"));
    expect(courseParsed.tab).toBe("bank");
    expect(courseParsed.courseId).toBe("c_phys");

    const runParsed = parseReviewScopeFromSearchParams(new URLSearchParams("run=run_xyz"));
    expect(runParsed.tab).toBe("history");
    expect(runParsed.sessionRunId).toBe("run_xyz");

    const encoded = encodeReviewScopeToSearchParams({
      tab: "diagnosis",
      gradeBand: "high_school",
      subjectId: "h_phys",
      moduleId: "h_phys.m3",
    });
    expect(encoded.toString()).toBe("tab=diagnosis&grade=high_school&subject=h_phys&module=h_phys.m3");
  });

  it("renders ReviewWorkbenchShell with 4-level ScopeTree, preserves 2-arg getPracticeSummary, and syncs URL on tree & tab clicks", async () => {
    render(<ReviewWorkbenchShell />);

    expect(await screen.findByTestId("review-scope-tree")).toBeVisible();
    expect(practiceApi.getPracticeSummary).toHaveBeenCalledWith("", "*");
    expect(screen.getByTestId("start-daily-learning-btn")).toBeVisible();

    // Active subject h_phys is visible; inactive j_math is tucked under exploreMoreSubjects
    const hPhysNode = await screen.findByTestId("review-tree-subject-h_phys");
    expect(hPhysNode).toBeVisible();
    expect(hPhysNode.textContent).not.toContain("5 · 68%");
    expect(screen.getByTestId("review-tree-overview").textContent).not.toContain("7 · 24");
    expect(screen.queryByTestId("review-tree-subject-j_math")).toBeNull();
    fireEvent.click(screen.getByTestId("review-tree-explore-more-btn"));
    expect(screen.getByTestId("review-tree-subject-j_math")).toBeVisible();

    // Clicking subject updates URL query and switches to diagnosis tab cleanly
    fireEvent.click(screen.getByTestId("review-tree-subject-h_phys"));
    expect(mockReplace).toHaveBeenCalledWith(
      "/learning/practice?grade=high_school&subject=h_phys",
      { scroll: false },
    );

    const diagnosis = screen.getByTestId("review-tab-diagnosis");
    expect(diagnosis).toHaveClass("transition-shadow");
    fireEvent.click(diagnosis);
    expect(diagnosis).toHaveAttribute("aria-selected", "true");
    expect(mockReplace).toHaveBeenLastCalledWith(
      "/learning/practice?tab=diagnosis&grade=high_school&subject=h_phys",
      { scroll: false },
    );
    expect(await screen.findByTestId("subject-diagnosis-panel")).toBeVisible();
  });

  it("renders SubjectDiagnosisPanel with module matrix, KaTeX misconception bridge, and launches prereq detour", async () => {
    vi.mocked(workbenchApi.launchPrereqDetour).mockResolvedValue({
      status: "pushed",
      href: "/learning/mastery/path_h_math",
    });
    const onStartTargeted = vi.fn();
    render(
      <ReviewSubjectDiagnosisPanel
        subjectId="h_phys"
        workspaceId="*"
        overview={MOCK_OVERVIEW}
        onStartTargeted={onStartTargeted}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    const modRow = await screen.findByTestId("module-mastery-row-h_phys.m3");
    expect(modRow).toBeVisible();
    expect(modRow.textContent).not.toContain("KCs");
    expect(screen.getByTestId("diagnosis-kpi-strip").textContent).not.toContain("5 · 4");
    const mcItem = screen.getByTestId("misconception-rank-item-hp_lorentz_sign");
    expect(mcItem).toBeVisible();
    expect(mcItem.querySelector(".katex")).not.toBeNull();

    fireEvent.click(screen.getByTestId("diagnosis-focus-module-h_phys.m3"));
    expect(onStartTargeted).toHaveBeenCalledWith({
      subjectId: "h_phys",
      moduleId: "h_phys.m3",
    });

    fireEvent.click(screen.getByTestId("diagnosis-launch-detour-0"));
    await waitFor(() => {
      expect(workbenchApi.launchPrereqDetour).toHaveBeenCalledWith(
        "h_phys",
        expect.objectContaining({
          weak_kc_id: "h_phys.m3.k2",
          prereq_kc_id: "h_math.m5.k1",
        }),
        "*",
      );
      expect(mockPush).toHaveBeenCalledWith("/learning/mastery/path_h_math");
    });
  });

  it("renders PracticeHistoryTimeline with KaTeX and opens QuestionAttemptDrawer with ScratchpadStepAuditCard", async () => {
    const scope = parseReviewScopeFromSearchParams(new URLSearchParams("tab=history"));
    const onOpenEntry = vi.fn();
    render(
      <PracticeHistoryTimeline
        scope={scope}
        onOpenEntry={onOpenEntry}
        onRetryMistakes={vi.fn()}
      />,
    );

    const row = await screen.findByTestId("history-attempt-row-ev_101");
    expect(row.querySelector(".katex")).not.toBeNull();
    fireEvent.click(row);
    expect(onOpenEntry).toHaveBeenCalledWith(42);

    render(
      <QuestionAttemptDrawer
        entryId={42}
        workspaceId="*"
        onClose={vi.fn()}
        onRedoQuestion={vi.fn()}
      />,
    );

    expect(await screen.findByTestId("question-attempt-drawer")).toBeVisible();
    expect(await screen.findByTestId("scratchpad-step-audit-card")).toBeVisible();
    expect(screen.getByTestId("drawer-attempt-item-1")).toHaveTextContent("hypercorrection");
  });

  it("renders >6 items in PracticeRoundRecap without truncation and exposes 3 direct actions in PracticeCompletion", async () => {
    const eightItems = Array.from({ length: 8 }, (_, idx) => ({
      id: idx + 1,
      question: `Problem #${idx + 1}: solve $x=${idx + 1}$`,
      due_at: 1700100000,
      interval_days: 2,
      is_mistake: idx === 0 ? 1 : 0,
      streak: 1,
      review_count: 1,
      is_correct: idx !== 0,
      rating: idx === 0 ? "again" : "good",
      user_answer: "0",
      correct_answer: String(idx + 1),
      explanation: "Direct substitution.",
    }));

    const recap: RoundRecap = {
      total: 8,
      clearedCount: 7,
      againCount: 1,
      durationSec: 60,
      items: eightItems,
      momentum: {
        comboCount: 1,
        shieldAvailable: false,
        momentumTotal: 10,
        redeemedBounties: 0,
      },
    };

    const retryMistakes = vi.fn();
    render(
      <PracticeCompletion
        cramOnly={false}
        roundAgainCount={0}
        againCount={1}
        backLabel={undefined}
        complete
        mode="minimal"
        nextDue={1700100000}
        onClose={vi.fn()}
        phase2NewLesson={null}
        questions={[]}
        recapFailed={false}
        retryMistakes={retryMistakes}
        roundRecaps={[{ key: "w1", recap }]}
        saved={8}
        sessionRunId="run_8_items"
        sessionWorkspaceId=""
        setRecapAttempt={vi.fn()}
        skipped={0}
        t={((k: string, opts?: Record<string, unknown>) => (opts?.count !== undefined ? `${k}:${opts.count}` : k)) as never}
      />,
    );

    // All 8 items rendered (no .slice(0, 6) truncation!)
    expect(screen.getByTestId("recap-item-7")).toBeVisible();
    expect(screen.getByTestId("recap-item-8")).toBeVisible();
    expect(screen.getByTestId("recap-item-8").querySelector(".katex")).not.toBeNull();

    const retryBtn = screen.getByTestId("recap-retry-mistakes-btn");
    fireEvent.click(retryBtn);
    expect(retryMistakes).toHaveBeenCalledTimes(1);

    const historyLink = screen.getByTestId("recap-view-history-link");
    expect(historyLink).toHaveAttribute(
      "href",
      "/learning/practice?tab=history&run=run_8_items",
    );
  });

  it("keeps QuestionBankSection on tab=bank when clearing course filter", async () => {
    mockSearchString = "tab=bank&course=c_phys";
    render(<QuestionBankSection />);

    const clearBtn = await screen.findByTestId("bank-clear-course-btn");
    fireEvent.click(clearBtn);
    expect(mockReplace).toHaveBeenCalledWith(
      "/learning/practice?tab=bank",
      { scroll: false },
    );
  });

  it("persists cramOnly attempts via savePracticeReview with cram_only=true and session_run_id without mutating nextDue", async () => {
    vi.mocked(practiceApi.getPracticeQuestion).mockResolvedValue({
      entry: {
        id: 99,
        session_id: "s1",
        session_title: "Physics",
        turn_id: "",
        question_id: "q99",
        question: "State Newton's 2nd law",
        question_type: "short_answer",
        options: {},
        difficulty: "",
        user_answer: "",
        source: "deep_question",
        material_id: "",
        material_title: "",
        section_id: "",
        section_title: "",
        score_trend: "new",
        is_correct: false,
        resolved: false,
        bookmarked: false,
        followup_session_id: "",
        created_at: 1,
        updated_at: 1,
      },
      state: { version: 2, review_count: 1, is_mistake: true, due_at: 100 },
    });
    vi.mocked(practiceApi.savePracticeReview).mockResolvedValue({
      entry_id: 99,
      version: 2,
      due_at: 999999,
      interval_days: 1,
      is_mistake: true,
      correct: true,
      rating: "good",
    } as never);

    const onSaved = vi.fn();
    const hookRef: { current: ReturnType<typeof usePracticeTurn> | null } = { current: null };
    function Harness() {
      const state = usePracticeTurn({
        id: 99,
        cramOnly: true,
        pocket: {
          open: false,
          setOpen: vi.fn(),
          setListening: vi.fn(),
          register: () => () => {},
          sessionRunId: "run_cram_1",
        } as never,
        onSaved,
        onSkip: vi.fn(),
        onBusy: vi.fn(),
      });
      useEffect(() => {
        hookRef.current = state;
      }, [state]);
      return null;
    }
    render(<Harness />);
    await waitFor(() => expect(hookRef.current?.question?.entry.id).toBe(99));

    await act(async () => {
      await hookRef.current?.rate("good");
    });

    expect(practiceApi.savePracticeReview).toHaveBeenCalledWith(
      99,
      expect.objectContaining({
        cram_only: true,
        session_run_id: "run_cram_1",
        rating: "good",
      }),
      undefined,
    );
    expect(onSaved).toHaveBeenCalledWith(null, "good", undefined);
  });

  it("keeps bank tab fetches bounded (no infinite loop) and opens QuestionAttemptDrawer on card click with stopPropagation", async () => {
    const sampleEntry: notebookApi.NotebookEntry = {
      id: 42,
      session_id: "",
      session_title: "",
      turn_id: "",
      question_id: "q42",
      question: "Solve $x^2+1=0$ over $\\mathbb{C}$.",
      question_type: "choice",
      options: { A: "$x=1$", B: "$x=\\pm i$" },
      correct_answer: "B",
      explanation: "Because $i^2 = -1$.",
      difficulty: "medium",
      user_answer: "A",
      source: "import",
      material_id: "m1",
      material_title: "Algebra",
      section_id: "s1",
      section_title: "Complex",
      score_trend: "new",
      is_correct: false,
      resolved: false,
      bookmarked: false,
      followup_session_id: "",
      created_at: 1700000000,
      updated_at: 1700000000,
      categories: [],
    };
    vi.mocked(notebookApi.listNotebookEntries).mockResolvedValue({
      items: [sampleEntry],
      total: 1,
    });
    vi.mocked(notebookApi.getQuestionBankStats).mockResolvedValue({
      total: 1,
      wrong: 1,
      unresolved: 1,
      bookmarked: 0,
      uncategorized: 1,
    });
    vi.mocked(workbenchApi.getQuestionAttemptArchive).mockResolvedValue({
      entry: {
        id: 42,
        question: "Solve $x^2+1=0$ over $\\mathbb{C}$.",
        question_type: "choice",
        options: { A: "$x=1$", B: "$x=\\pm i$" },
        correct_answer: "B",
        explanation: "Because $i^2 = -1$.",
        grade_band: "high_school",
        subject_id: "h_math",
        subject_name: "High School Math",
        module_id: "h_math.m1",
        module_name: "Complex Numbers",
        knowledge_point_id: "h_math.m1.k1",
        kc_label: "Imaginary Unit",
        resolved: false,
      },
      review_state: null,
      attempts: [
        {
          attempt_key: "ev_42",
          request_id: "req_42",
          session_run_id: "run_42",
          occurred_at: 1700000000,
          user_answer: "A",
          rating: "again",
          is_correct: false,
          hint_level_used: 0,
          answer_revealed: false,
          is_cram: false,
          confidence: "certain",
          cbm_quadrant: "calibrated",
          misconception_code: "",
          misconception_tag: "",
          misconception_bridge: "",
          response_time_ms: 4000,
          grading_mode: "exact",
          score_earned: 0,
          score_max: 1,
          feedback_summary: "",
          transcribed_steps: [],
          step_verdicts: [],
          earliest_error_step: null,
          rubric_items: [],
          scratchpad_image_urls: [],
        },
      ],
      transfer_challenges: [],
    });

    mockSearchString = "tab=bank";
    render(<ReviewWorkbenchShell />);

    const stem = await screen.findByTestId("question-stem");
    expect(stem).toBeVisible();
    expect(stem.querySelector(".katex")).not.toBeNull();

    // Give React effects a microtask tick to confirm no runaway loop occurs.
    await act(async () => {
      await Promise.resolve();
    });
    expect(vi.mocked(practiceApi.getPracticeSummary).mock.calls.length).toBeLessThanOrEqual(2);
    expect(vi.mocked(workbenchApi.getSubjectsOverview).mock.calls.length).toBeLessThanOrEqual(2);
    expect(vi.mocked(notebookApi.listNotebookEntries).mock.calls.length).toBeLessThanOrEqual(2);

    // Clicking the card checkbox must NOT open QuestionAttemptDrawer.
    fireEvent.click(screen.getByRole("checkbox", { name: "Select" }));
    expect(screen.queryByTestId("question-attempt-drawer")).toBeNull();

    // Mutating bookmark triggers refresh once (bounded).
    const beforeRefreshCount = vi.mocked(practiceApi.getPracticeSummary).mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: "Mark question" }));
    await waitFor(() => {
      expect(vi.mocked(notebookApi.updateNotebookEntry)).toHaveBeenCalledWith(42, {
        bookmarked: true,
      });
    });
    await waitFor(() => {
      expect(vi.mocked(practiceApi.getPracticeSummary).mock.calls.length).toBe(
        beforeRefreshCount + 1,
      );
    });

    // Clicking "View details" or question stem opens QuestionAttemptDrawer with KaTeX & resolved toggle.
    fireEvent.click(screen.getByTestId("question-card-inspect-42"));
    const drawer = await screen.findByTestId("question-attempt-drawer");
    expect(drawer).toBeVisible();
    expect(drawer.querySelector(".katex")).not.toBeNull();
    expect(drawer.querySelector("details")?.hasAttribute("open")).toBe(true);

    const resolveBtn = screen.getByTestId("drawer-toggle-resolved-btn");
    expect(resolveBtn).toHaveTextContent("Mark Resolved");
    fireEvent.click(resolveBtn);
    await waitFor(() => {
      expect(vi.mocked(notebookApi.updateNotebookEntry)).toHaveBeenCalledWith(42, {
        resolved: true,
      });
    });
  });

  it("renders Your Answer inside open details for non-MCQ backend payloads and avoids stale notice on reload failure", async () => {
    const onChanged = vi.fn();
    render(
      <QuestionAttemptDrawer
        entryId={42}
        workspaceId="*"
        onClose={vi.fn()}
        onChanged={onChanged}
      />,
    );

    const drawer = await screen.findByTestId("question-attempt-drawer");
    const details = drawer.querySelector("details");
    expect(details).not.toBeNull();
    expect(details?.hasAttribute("open")).toBe(true);
    expect(details).toHaveTextContent("Your Answer");
    expect(details).toHaveTextContent("qvB");

    // Simulate reload failing after updateNotebookEntry succeeds.
    vi.mocked(workbenchApi.getQuestionAttemptArchive).mockRejectedValueOnce(
      new Error("Reload failed"),
    );
    const resolveBtn = screen.getByTestId("drawer-toggle-resolved-btn");
    expect(resolveBtn).toHaveTextContent("Mark Resolved");
    fireEvent.click(resolveBtn);

    await waitFor(() => {
      expect(onChanged).toHaveBeenCalledTimes(1);
      expect(screen.getByTestId("drawer-toggle-resolved-btn")).toHaveTextContent("Reopen Review");
    });
    expect(screen.getByText("Reload failed")).toBeVisible();
    // Ensure no contradictory success notice banner is displayed alongside the error.
    expect(drawer.querySelector('[data-tone="success"]')).toBeNull();
  });

  it("Fix 16-2: handles create_required detour without false stack_full notice, forwards sample content_workspace_id, and localizes cbm_quadrant", async () => {
    vi.mocked(workbenchApi.getSubjectDiagnosis).mockResolvedValueOnce({
      subject_id: "u_linalg",
      subject_name: "Linear Algebra",
      grade_band: "university",
      days: 30,
      kpis: {
        covered_kcs: 2,
        total_kcs: 10,
        avg_mastery_pct: 55,
        avg_r_pct: 70,
        independent_accuracy_pct: 60,
        independent_graded: 5,
        due_count: 2,
        unresolved_mistakes: 1,
        leech_count: 0,
      },
      modules: [],
      top_misconceptions: [
        {
          code: "row_op_sign_error",
          tag: "Row operation sign flip",
          bridge: "Track determinant scaling per row swap.",
          hit_count: 3,
          last_hit_at: 1700000000,
          prerequisite_atlas_id: "h_math.m1.k1",
          sample_entry_ids: [88],
          sample_entries: [{ entry_id: 88, content_workspace_id: "ws_linalg" }],
        },
      ],
      prereq_root_causes: [
        {
          weak_kc_id: "u_linalg.m1.k1",
          weak_kc_name: "Determinants",
          weak_module_id: "u_linalg.m1",
          prereq_kc_id: "h_math.m1.k1",
          prereq_kc_name: "Algebraic signs",
          prereq_subject_id: "h_math",
          prereq_subject_name: "High Math",
          hop_depth: 1,
          prereq_mastery_pct: 40,
          trigger_misconception_code: "row_op_sign_error",
          recommended_detour_path_id: "",
        },
      ],
    });
    vi.mocked(workbenchApi.launchPrereqDetour).mockResolvedValueOnce({
      status: "create_required",
      href: "/learning/mastery/new?atlas_subject=h_math",
    });

    const onInspectEntry = vi.fn();
    render(
      <ReviewSubjectDiagnosisPanel
        subjectId="u_linalg"
        workspaceId="*"
        overview={null}
        onStartTargeted={vi.fn()}
        onInspectEntry={onInspectEntry}
        onOpenExport={vi.fn()}
      />,
    );

    const launchBtn = await screen.findByTestId("diagnosis-launch-detour-0");
    fireEvent.click(launchBtn);

    expect(
      await screen.findByText(
        "No matching Mastery Path exists yet for this prerequisite. Create one to start targeted patching.",
      ),
    ).toBeVisible();
    expect(screen.queryByText(/stack is full/i)).toBeNull();
    expect(screen.getByRole("button", { name: "Create Mastery Path" })).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "#88" }));
    expect(onInspectEntry).toHaveBeenCalledWith(88, "ws_linalg");

    // Global review default scope stays "*" even if activeWorkspaceId was set earlier
    localStorage.setItem("dt.active_workspace_id", "ws_prev");
    mockSearchString = "tab=diagnosis&subject=u_linalg";
    render(<ReviewWorkbenchShell />);
    await waitFor(() => {
      expect(vi.mocked(workbenchApi.getSubjectDiagnosis)).toHaveBeenCalledWith(
        "u_linalg",
        expect.objectContaining({ workspaceId: "*" }),
      );
    });
    localStorage.removeItem("dt.active_workspace_id");
    mockSearchString = "";

    // CBM quadrant localized cleanly instead of raw snake_case
    vi.mocked(workbenchApi.getQuestionAttemptArchive).mockResolvedValueOnce({
      entry: {
        id: 88,
        question: "Find $\\det(A)$",
        question_type: "short_answer",
        options: {},
        correct_answer: "-2",
        explanation: "Use $ad - bc$.",
        grade_band: "university",
        subject_id: "u_linalg",
        subject_name: "Linear Algebra",
        module_id: "u_linalg.m1",
        module_name: "Determinants",
        knowledge_point_id: "u_linalg.m1.k1",
        kc_label: "Determinants",
      },
      review_state: null,
      attempts: [
        {
          attempt_key: "ev_88",
          request_id: "req_88",
          session_run_id: "run_88",
          occurred_at: 1700000000,
          rating: "good",
          user_answer: "-2",
          is_correct: true,
          hint_level_used: 0,
          answer_revealed: false,
          is_cram: false,
          confidence: "guess",
          response_time_ms: 4000,
          cbm_quadrant: "lucky_guess",
          misconception_code: "",
          misconception_tag: "",
          misconception_bridge: "",
          grading_mode: "sympy",
          score_earned: 1,
          score_max: 1,
          feedback_summary: "Correct",
          transcribed_steps: [],
          step_verdicts: [],
          earliest_error_step: null,
          rubric_items: [],
          scratchpad_image_urls: [],
        },
      ],
      transfer_challenges: [],
    });
    render(
      <QuestionAttemptDrawer entryId={88} workspaceId="ws_linalg" onClose={vi.fn()} />,
    );
    expect(await screen.findByTestId("drawer-attempt-item-1")).toHaveTextContent(
      "Lucky guess",
    );
    expect(vi.mocked(workbenchApi.getQuestionAttemptArchive)).toHaveBeenCalledWith(
      88,
      "ws_linalg",
    );
  });

  it("B4a: hides LearningShell subbar, lazy-loads today tab only when active, avoids force:true on mount, and guards entry_id=null history rows", async () => {
    mockSearchString = "tab=diagnosis&subject=h_phys";
    render(<ReviewWorkbenchShell />);

    expect(await screen.findByTestId("subject-diagnosis-panel")).toBeVisible();
    expect(screen.queryByTestId("learning-workspace-subbar")).toBeNull();
    expect(workbenchApi.getSubjectsOverview).toHaveBeenCalledWith(
      expect.objectContaining({ workspaceId: "*", force: false }),
    );
    expect(practiceApi.getUnifiedTodayQueue).not.toHaveBeenCalled();
    expect(closedLoopApi.fetchStagedCards).not.toHaveBeenCalled();

    cleanup();
    const onOpenEntry = vi.fn();
    vi.mocked(workbenchApi.getPracticeHistory).mockResolvedValueOnce({
      items: [
        {
          attempt_key: "cel_900",
          entry_id: null,
          request_id: "req_cel_900",
          session_run_id: "",
          occurred_at: 1700000100,
          subject_id: "j_math",
          subject_name: "Junior High Math",
          module_id: "j_math.u01",
          module_name: "Rational Numbers",
          kc_id: "j_math.u01.t01.s1",
          kc_label: "Signed Addition",
          question_preview: "Placement check $2+(-3)$",
          user_answer_preview: "-1",
          verdict_badge: "independent",
          rating: "good",
          is_correct: true,
          hint_level_used: 0,
          answer_revealed: false,
          is_cram: false,
          has_open_appeal: false,
          misconception_code: "",
          misconception_tag: "",
          response_time_ms: 3000,
          source: "placement",
          has_handwriting: false,
          has_step_audit: false,
          content_workspace_id: "",
          content_workspace_name: "",
        },
      ],
      session_runs: [],
      next_cursor: null,
      has_more: false,
      unavailable_workspaces: [],
    });

    render(
      <PracticeHistoryTimeline
        scope={parseReviewScopeFromSearchParams(new URLSearchParams("tab=history"))}
        onOpenEntry={onOpenEntry}
        onRetryMistakes={vi.fn()}
      />,
    );

    const celRow = await screen.findByTestId("history-attempt-row-cel_900");
    expect(celRow).toHaveTextContent("Independent");
    expect(celRow).toBeDisabled();
    fireEvent.click(celRow);
    expect(onOpenEntry).not.toHaveBeenCalled();
  });
});
