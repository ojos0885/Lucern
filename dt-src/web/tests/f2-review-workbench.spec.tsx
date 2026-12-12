import { useEffect } from "react";
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import {
  clearNextCardPrefetchCache,
  readPrefetchedPracticeAppeals,
  readPrefetchedPracticeQuestion,
  useNextCardPrefetch,
} from "@/features/review/hooks/useNextCardPrefetch";
import { resetFocusRevalidateForTest } from "@/lib/focus-revalidate";
import {
  getWorkbenchBootstrap,
  invalidateReviewOverviewCache,
  readCachedScopedPracticeSummary,
  readCachedSubjectsOverview,
  type ReviewWorkbenchBootstrapResponse,
} from "@/features/review/transport/review-workbench-api";
import { ReviewWorkbenchShell } from "@/features/review/components/ReviewWorkbenchShell";
import { ReviewSubjectDiagnosisPanel } from "@/features/review/components/ReviewSubjectDiagnosisPanel";
import { TodayReviewTab } from "@/features/review/components/TodayReviewTab";
import { DailyChart } from "@/components/learning/practice/insights/DailyChart";
import { PracticeSession } from "@/components/learning/practice/PracticeSession";
import { setSubjectFocusScope, SUBJECT_FOCUS_ALL } from "@/hooks/useSubjectFocusScope";
import type { PracticeQuestion } from "@/lib/practice-api";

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

initI18n("en");

const SAMPLE_BOOTSTRAP: ReviewWorkbenchBootstrapResponse = {
  subjects_overview: {
    timezone: "UTC",
    total_cards: 12,
    total_due: 4,
    total_overdue: 1,
    uncategorized_count: 0,
    backfill_pending: false,
    unavailable_workspaces: [],
    stem_groups: {
      junior_high: [],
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
          covered_kcs: 6,
          total_cards: 12,
          due_count: 4,
          overdue_count: 1,
          unresolved_mistakes: 2,
          leech_count: 0,
          avg_mastery_pct: 55,
          avg_retrievability_pct: 80,
          modules: [],
        },
      ],
      university: [],
    },
    custom_subjects: [],
  },
  practice_summary: {
    total: 12,
    mistakes: 2,
    due: 4,
    overdue: 1,
    reviewed_today: 3,
    next_due_at: null,
    day_end: 1000,
    timezone: "UTC",
    daily_budget: 20,
    avg_retrievability: 0.84,
    projected_retrievability: 0.9,
  },
  staged_cards: {
    items: [],
    auto_enqueued_items: [],
    auto_enqueued_count: 0,
    pending_count: 0,
    accepted_count: 0,
    discarded_count: 0,
    acceptance_rate_pct: null,
  },
  today_queue: {
    total_due: 4,
    daily_budget: 20,
    estimated_minutes: 10,
    breakdown: { practice: 4, mastery: 0, sprint: 0 },
    items: [
      {
        kind: "practice",
        id: "101",
        kc_id: "h_phys.m1.k1",
        kc_label: "Newton 2nd Law",
        title: "Net force on block",
        subtitle: "Mechanics",
        retrievability: 0.72,
        p_mastery: 0.65,
        href: "/learning/practice?question=101",
      },
      {
        kind: "practice",
        id: "102",
        kc_id: "h_math.m1.k1",
        kc_label: "Quadratic Roots",
        title: "Solve $x^2 - 4 = 0$",
        subtitle: "Algebra",
        retrievability: 0.68,
        p_mastery: 0.52,
        href: "/learning/practice?question=102",
      },
    ],
    kc_mastery_summary: [
      {
        kc_id: "h_phys.m1.k1",
        label: "Newton 2nd Law",
        p_mastery: 0.65,
        verified_attempts: 2,
        card_count: 3,
        due_count: 1,
        avg_retrievability: 0.72,
        next_review_at: null,
        status: "in_progress",
      },
      {
        kc_id: "h_math.m1.k1",
        label: "Quadratic Roots",
        p_mastery: 0.52,
        verified_attempts: 1,
        card_count: 2,
        due_count: 1,
        avg_retrievability: 0.68,
        next_review_at: null,
        status: "weak",
      },
    ],
  },
  reminder_prefs: {
    enabled: false,
    reminder_time: "20:00",
    asked_once: true,
    timezone: "UTC",
    calendar_event_id: "",
    updated_at: 1,
  },
  degraded_widgets: [],
};

function makeQuestionPayload(id: number): PracticeQuestion {
  return {
    entry: {
      id,
      session_id: "s1",
      session_title: "Physics",
      turn_id: "",
      question_id: `q_${id}`,
      question: `Question #${id}: compute $F = ma$`,
      question_type: "short_answer",
      options: {},
      difficulty: "medium",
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
      created_at: 100,
      updated_at: 100,
    },
    state: {
      version: 1,
      review_count: 0,
      is_mistake: false,
      due_at: 100,
    },
  };
}

describe("F2 Track C — Review 1-RTT Bootstrap, Warm-Paper Skeletons & Next-Card Prefetch", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockSearchString = "";
    invalidateReviewOverviewCache();
    clearNextCardPrefetchCache();
    resetFocusRevalidateForTest();
    setSubjectFocusScope(SUBJECT_FOCUS_ALL);
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        disconnect() {}
      },
    );
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("loads ReviewWorkbenchShell in 1 RTT via /workbench-bootstrap, commits once, and seeds clientCache", async () => {
    const requestedUrls: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      requestedUrls.push(url);
      if (url.includes("/api/question-notebook/practice/workbench-bootstrap")) {
        return new Response(JSON.stringify(SAMPLE_BOOTSTRAP), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/question-notebook/practice/questions/")) {
        const id = Number(url.match(/questions\/(\d+)/)?.[1] ?? "101");
        if (url.endsWith("/appeals")) {
          return new Response(JSON.stringify([]), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response(JSON.stringify(makeQuestionPayload(id)), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/diagnosis")) {
        return new Response(
          JSON.stringify({
            subject_id: "h_phys",
            subject_name: "High School Physics",
            grade_band: "high_school",
            days: 30,
            kpis: {
              covered_kcs: 6,
              total_kcs: 30,
              avg_mastery_pct: 55,
              avg_r_pct: 80,
              independent_accuracy_pct: 70,
              independent_graded: 10,
              due_count: 4,
              unresolved_mistakes: 2,
              leech_count: 0,
            },
            modules: [],
            top_misconceptions: [],
            prereq_root_causes: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/history")) {
        return new Response(
          JSON.stringify({
            items: [],
            session_runs: [],
            next_cursor: null,
            has_more: false,
            unavailable_workspaces: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("closed-book")) {
        return new Response(JSON.stringify({ count: 0, retests: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<ReviewWorkbenchShell />);

    expect(await screen.findByTestId("review-tree-subject-h_phys")).toBeVisible();
    expect(screen.getByTestId("unified-today-queue-strip")).toBeVisible();

    const bootstrapHits = requestedUrls.filter((u) =>
      u.includes("/api/question-notebook/practice/workbench-bootstrap"),
    );
    expect(bootstrapHits).toHaveLength(1);
    expect(requestedUrls.some((u) => u.includes("/subjects/overview"))).toBe(false);
    expect(requestedUrls.some((u) => u.includes("/practice/summary"))).toBe(false);
    expect(requestedUrls.some((u) => u.includes("/staged-cards"))).toBe(false);
    expect(requestedUrls.some((u) => u.includes("/today-queue"))).toBe(false);
    expect(requestedUrls.some((u) => u.includes("/reminder-prefs"))).toBe(false);

    // Client cache is seeded for downstream readers
    expect(readCachedSubjectsOverview({ workspaceId: "*" })?.total_cards).toBe(12);
    expect(readCachedScopedPracticeSummary({}, "*")?.due).toBe(4);
  });

  it("falls back cleanly to the 5 individual endpoints when /workbench-bootstrap returns 404", async () => {
    const requestedUrls: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      requestedUrls.push(url);
      if (url.includes("/workbench-bootstrap")) {
        return new Response(JSON.stringify({ detail: "Not Found" }), {
          status: 404,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/subjects/overview")) {
        return new Response(JSON.stringify(SAMPLE_BOOTSTRAP.subjects_overview), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/practice/summary")) {
        return new Response(JSON.stringify(SAMPLE_BOOTSTRAP.practice_summary), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/staged-cards")) {
        return new Response(JSON.stringify(SAMPLE_BOOTSTRAP.staged_cards), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/today-queue")) {
        return new Response(JSON.stringify(SAMPLE_BOOTSTRAP.today_queue), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/reminder-prefs")) {
        return new Response(JSON.stringify(SAMPLE_BOOTSTRAP.reminder_prefs), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/diagnosis")) {
        return new Response(
          JSON.stringify({
            subject_id: "h_phys",
            subject_name: "High School Physics",
            grade_band: "high_school",
            days: 30,
            kpis: {
              covered_kcs: 6,
              total_kcs: 30,
              avg_mastery_pct: 55,
              avg_r_pct: 80,
              independent_accuracy_pct: 70,
              independent_graded: 10,
              due_count: 4,
              unresolved_mistakes: 2,
              leech_count: 0,
            },
            modules: [],
            top_misconceptions: [],
            prereq_root_causes: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/history")) {
        return new Response(
          JSON.stringify({
            items: [],
            session_runs: [],
            next_cursor: null,
            has_more: false,
            unavailable_workspaces: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("closed-book")) {
        return new Response(JSON.stringify({ count: 0, retests: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    const res = await getWorkbenchBootstrap({}, { workspaceId: "*", allWorkspaces: true });
    expect(res.subjects_overview.total_cards).toBe(12);
    expect(res.practice_summary.due).toBe(4);
    expect(res.today_queue?.total_due).toBe(4);
    expect(requestedUrls.some((u) => u.includes("/subjects/overview"))).toBe(true);
    expect(requestedUrls.some((u) => u.includes("/practice/summary"))).toBe(true);
    expect(requestedUrls.some((u) => u.includes("/staged-cards"))).toBe(true);
    expect(requestedUrls.some((u) => u.includes("/today-queue"))).toBe(true);
    expect(requestedUrls.some((u) => u.includes("/reminder-prefs"))).toBe(true);

    // Verify ReviewWorkbenchShell fallback on 404 loads today-tab widgets on tab=today
    requestedUrls.length = 0;
    invalidateReviewOverviewCache();
    resetFocusRevalidateForTest();
    mockSearchString = "";
    render(<ReviewWorkbenchShell />);
    expect(await screen.findByTestId("unified-today-queue-strip")).toBeVisible();
    await waitFor(() => {
      expect(requestedUrls.some((u) => u.includes("/staged-cards"))).toBe(true);
      expect(requestedUrls.some((u) => u.includes("/today-queue"))).toBe(true);
      expect(requestedUrls.some((u) => u.includes("/reminder-prefs"))).toBe(true);
    });
    cleanup();

    // Verify ReviewWorkbenchShell fallback on 404 does NOT lazy-load today-tab widgets on tab=diagnosis (B4a)
    requestedUrls.length = 0;
    invalidateReviewOverviewCache();
    resetFocusRevalidateForTest();
    mockSearchString = "tab=diagnosis&subject=h_phys";
    render(<ReviewWorkbenchShell />);
    expect(await screen.findByTestId("subject-diagnosis-panel")).toBeVisible();
    expect(requestedUrls.some((u) => u.includes("/staged-cards"))).toBe(false);
    expect(requestedUrls.some((u) => u.includes("/today-queue"))).toBe(false);
    expect(requestedUrls.some((u) => u.includes("/reminder-prefs"))).toBe(false);
  });

  it("renders a warm-paper 2x2 diagnosis skeleton instead of an isolated Loader2 spinner without internal jargon", async () => {
    let resolveDiag!: (value: Response) => void;
    const pendingDiag = new Promise<Response>((resolve) => {
      resolveDiag = resolve;
    });

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/diagnosis")) {
          return pendingDiag;
        }
        return new Response(JSON.stringify({ items: [], session_runs: [], next_cursor: null, has_more: false, unavailable_workspaces: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }),
    );

    render(
      <ReviewSubjectDiagnosisPanel
        subjectId="h_phys"
        workspaceId="*"
        overview={SAMPLE_BOOTSTRAP.subjects_overview}
        onStartTargeted={vi.fn()}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    const skeleton = await screen.findByTestId("subject-diagnosis-skeleton");
    expect(skeleton).toBeVisible();
    expect(skeleton).toHaveAttribute("aria-busy", "true");
    expect(screen.getByTestId("diagnosis-skeleton-kpi-strip").children).toHaveLength(5);
    expect(screen.getByTestId("diagnosis-skeleton-2x2-grid").children).toHaveLength(4);
    expect(skeleton.textContent).not.toMatch(/\b(?:FSRS|BKT|KST|L0|L1|L2)\b/);

    // Cleanly resolve pending request on teardown
    resolveDiag(
      new Response(
        JSON.stringify({
          subject_id: "h_phys",
          subject_name: "High School Physics",
          grade_band: "high_school",
          days: 30,
          kpis: {
            covered_kcs: 6,
            total_kcs: 30,
            avg_mastery_pct: 55,
            avg_r_pct: 80,
            independent_accuracy_pct: 70,
            independent_graded: 10,
            due_count: 4,
            unresolved_mistakes: 2,
            leech_count: 0,
          },
          modules: [],
          top_misconceptions: [],
          prereq_root_causes: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );
  });

  it("debounces DailyChart ResizeObserver updates at 120ms, skips duplicate widths, and cleans up on unmount", () => {
    vi.useFakeTimers();
    let resizeCallback: ResizeObserverCallback | null = null;
    const disconnectSpy = vi.fn();

    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(cb: ResizeObserverCallback) {
          resizeCallback = cb;
        }
        observe() {}
        disconnect() {
          disconnectSpy();
        }
      },
    );
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) =>
      window.setTimeout(() => cb(performance.now()), 16),
    );
    vi.stubGlobal("cancelAnimationFrame", (id: number) => window.clearTimeout(id));

    const { unmount } = render(
      <DailyChart
        rows={[
          { date: "2026-12-05", questions: 3, mistakes: 1, reviews: 5 },
          { date: "2026-12-06", questions: 5, mistakes: 0, reviews: 8 },
        ]}
        metric="reviews"
        color="var(--primary)"
        label="Reviews"
        style="line"
      />,
    );

    const svg = screen.getByRole("img");
    expect(svg).toHaveAttribute("viewBox", "0 0 600 184");

    // Burst resize events inside 120ms window
    act(() => {
      resizeCallback?.([{ contentRect: { width: 410 } } as ResizeObserverEntry], {} as ResizeObserver);
      vi.advanceTimersByTime(50);
      resizeCallback?.([{ contentRect: { width: 480 } } as ResizeObserverEntry], {} as ResizeObserver);
      vi.advanceTimersByTime(50);
      resizeCallback?.([{ contentRect: { width: 520.2 } } as ResizeObserverEntry], {} as ResizeObserver);
    });
    // Not yet updated before 120ms debounce expires
    expect(svg).toHaveAttribute("viewBox", "0 0 600 184");

    act(() => {
      vi.advanceTimersByTime(140);
    });
    expect(svg).toHaveAttribute("viewBox", "0 0 520 184");

    // Unmount cancels pending timer/rAF and disconnects observer
    act(() => {
      resizeCallback?.([{ contentRect: { width: 700 } } as ResizeObserverEntry], {} as ResizeObserver);
    });
    unmount();
    expect(disconnectSpy).toHaveBeenCalledTimes(1);
    act(() => {
      vi.advanceTimersByTime(200);
    });
  });

  it("prefetches queue[index+1..+2] with dedupe, aborts on workspace switch, and integrates with TodayReviewTab + SubjectFocusScope", async () => {
    const fetchQuestion = vi.fn(
      async (entryId: number, _ws?: string, signal?: AbortSignal) => {
        if (signal?.aborted) throw new DOMException("Aborted", "AbortError");
        return makeQuestionPayload(entryId);
      },
    );
    const fetchAppeals = vi.fn(async () => []);

    const { result, rerender, unmount } = renderHook(
      ({ currentIndex, workspaceId, queueIds }) =>
        useNextCardPrefetch({
          queueIds,
          currentIndex,
          workspaceId,
          enabled: true,
          prefetchQuestion: fetchQuestion,
          prefetchAppeals: fetchAppeals,
        }),
      {
        initialProps: {
          queueIds: [101, 102, 103, 104],
          currentIndex: 0,
          workspaceId: "ws_a",
        },
      },
    );

    await waitFor(() => {
      expect(fetchQuestion).toHaveBeenCalledTimes(2);
    });
    expect(fetchQuestion.mock.calls.map((c) => c[0])).toEqual([102, 103]);
    expect(readPrefetchedPracticeQuestion(102, "ws_a")?.entry.id).toBe(102);
    expect(readPrefetchedPracticeAppeals(102, "ws_a")).toEqual([]);
    expect(result.current.prefetchedIds).toEqual(expect.arrayContaining([102, 103]));

    // Advancing to index 1 dedupes 103 (already cached) and fetches only 104
    rerender({ queueIds: [101, 102, 103, 104], currentIndex: 1, workspaceId: "ws_a" });
    await waitFor(() => {
      expect(fetchQuestion).toHaveBeenCalledTimes(3);
    });
    expect(fetchQuestion.mock.calls[2][0]).toBe(104);

    // Switching workspace aborts previous controller and scopes new cache
    rerender({ queueIds: [101, 102, 103, 104], currentIndex: 0, workspaceId: "ws_b" });
    await waitFor(() => {
      expect(readPrefetchedPracticeQuestion(102, "ws_b")?.entry.id).toBe(102);
    });
    unmount();

    // TodayReviewTab filters unified queue with SubjectFocusScope and prefetches filtered practice cards
    const stubQuestionFetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/diagnosis")) {
        return new Response(
          JSON.stringify({
            subject_id: "h_phys",
            subject_name: "High School Physics",
            grade_band: "high_school",
            days: 30,
            kpis: {
              covered_kcs: 6,
              total_kcs: 30,
              avg_mastery_pct: 55,
              avg_r_pct: 80,
              independent_accuracy_pct: 70,
              independent_graded: 10,
              due_count: 4,
              unresolved_mistakes: 2,
              leech_count: 0,
            },
            modules: [],
            top_misconceptions: [],
            prereq_root_causes: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/history")) {
        return new Response(
          JSON.stringify({
            items: [],
            session_runs: [],
            next_cursor: null,
            has_more: false,
            unavailable_workspaces: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("closed-book")) {
        return new Response(JSON.stringify({ count: 0, retests: [] }), { status: 200 });
      }
      const id = Number(url.match(/questions\/(\d+)/)?.[1] ?? "101");
      if (url.endsWith("/appeals")) {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      return new Response(JSON.stringify(makeQuestionPayload(id)), { status: 200 });
    });
    vi.stubGlobal("fetch", stubQuestionFetch);

    setSubjectFocusScope("h_phys");
    render(
      <TodayReviewTab
        scope="*"
        workspaces={[]}
        summary={SAMPLE_BOOTSTRAP.practice_summary}
        unifiedQueue={{
          ...SAMPLE_BOOTSTRAP.today_queue!,
          items: SAMPLE_BOOTSTRAP.today_queue!.items.map((item) => ({
            ...item, content_workspace_id: "ws_filtered",
          })),
        }}
        stagedInbox={SAMPLE_BOOTSTRAP.staged_cards}
        visibleStagedItems={[]}
        visibleAutoEnqueuedItems={[]}
        stagedBusy={null}
        reminderPrefs={SAMPLE_BOOTSTRAP.reminder_prefs}
        reminderTimeDraft="20:00"
        setReminderTimeDraft={vi.fn()}
        reminderOpen={false}
        setReminderOpen={vi.fn()}
        reminderBusy={false}
        onSaveReminder={vi.fn()}
        onSyncReminderCalendar={vi.fn()}
        targetOpen={false}
        onToggleTarget={vi.fn()}
        examDateDraft=""
        setExamDateDraft={vi.fn()}
        budgetDraft={20}
        setBudgetDraft={vi.fn()}
        newPerDayDraft={15}
        setNewPerDayDraft={vi.fn()}
        savingTarget={false}
        boostingNew={false}
        onSaveStudyTarget={vi.fn()}
        onBoostExtraNew={vi.fn()}
        onDecideStaged={vi.fn()}
        onBatchStaged={vi.fn()}
        onUndoAutoEnqueued={vi.fn()}
        onChangeWorkspaceScope={vi.fn()}
        onStart={vi.fn()}
        onStartIds={vi.fn()}
        onOpenImport={vi.fn()}
        onRefresh={vi.fn()}
        onSetNotice={vi.fn()}
        starting={false}
        revision={0}
        isFocusedStudySurface={false}
        isResearchStudioSurface={false}
        hasNarrowTaxonomyScope={false}
        practiceMode="interleaved"
        onChangePracticeMode={vi.fn()}
      />,
    );

    const pillsContainer = await screen.findByTestId("kc-mastery-pills");
    expect(pillsContainer.textContent).toContain("Newton 2nd Law");
    expect(pillsContainer.textContent).not.toContain("Quadratic Roots");

    await waitFor(() => {
      expect(
        stubQuestionFetch.mock.calls.some(([u]) =>
          String(u).includes("/questions/101") && String(u).includes("dt_workspace=ws_filtered"),
        ),
      ).toBe(true);
    });
    expect(
      stubQuestionFetch.mock.calls.some(([u]) => String(u).includes("/questions/102")),
    ).toBe(false);
  });

  it("advances multi-card PracticeSession via live prefetch with zero redundant question/appeals fetches", async () => {
    const questionGets = new Map<number, number>();
    const appealsGets = new Map<number, number>();

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();

      const appealsMatch = url.match(/\/questions\/(\d+)\/appeals/);
      if (appealsMatch && method === "GET") {
        const id = Number(appealsMatch[1]);
        appealsGets.set(id, (appealsGets.get(id) ?? 0) + 1);
        return new Response(JSON.stringify([]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }

      const reviewMatch = url.match(/\/questions\/(\d+)\/review/);
      if (reviewMatch && method === "POST") {
        const id = Number(reviewMatch[1]);
        return new Response(
          JSON.stringify({
            entry_id: id,
            version: 2,
            rating: "good",
            is_mistake: false,
            correct: true,
            due_at: 200000,
            interval_days: 1,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }

      const questionMatch = url.match(/\/questions\/(\d+)(?:\?|$)/);
      if (questionMatch && method === "GET") {
        const id = Number(questionMatch[1]);
        questionGets.set(id, (questionGets.get(id) ?? 0) + 1);
        return new Response(JSON.stringify(makeQuestionPayload(id)), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }

      if (url.includes("/momentum")) {
        return new Response(
          JSON.stringify({ comboCount: 0, dailyTarget: 15, todayCount: 0, streakDays: 0 }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }

      return new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<PracticeSession ids={[201, 202, 203, 204]} onClose={vi.fn()} />);

    // Card 1 renders and idle prefetch populates cards 2 & 3 (202, 203)
    expect(await screen.findByText(/Question #201/)).toBeTruthy();
    await waitFor(() => {
      expect(readPrefetchedPracticeQuestion(202)?.entry.id).toBe(202);
      expect(readPrefetchedPracticeQuestion(203)?.entry.id).toBe(203);
      expect(readPrefetchedPracticeAppeals(202)).toEqual([]);
      expect(readPrefetchedPracticeAppeals(203)).toEqual([]);
    });

    // Advance card 1 -> card 2 (202): must consume prefetched cache and trigger live prefetch for card 4 (204)
    fireEvent.click(await screen.findByTestId("practice-skip-familiar-btn"));
    expect(await screen.findByText(/Question #202/)).toBeTruthy();
    await waitFor(() => {
      expect(readPrefetchedPracticeQuestion(204)?.entry.id).toBe(204);
      expect(readPrefetchedPracticeAppeals(204)).toEqual([]);
    });

    // Advance card 2 -> card 3 (203) -> card 4 (204)
    fireEvent.click(await screen.findByTestId("practice-skip-familiar-btn"));
    expect(await screen.findByText(/Question #203/)).toBeTruthy();

    fireEvent.click(await screen.findByTestId("practice-skip-familiar-btn"));
    expect(await screen.findByText(/Question #204/)).toBeTruthy();

    // Every card 201..204 must have been fetched AT MOST ONCE (1 live for 201, 1 prefetch each for 202/203/204; zero redundant fetches on turn open)
    for (const id of [201, 202, 203, 204]) {
      expect(questionGets.get(id)).toBe(1);
      expect(appealsGets.get(id)).toBe(1);
    }
  });
});
