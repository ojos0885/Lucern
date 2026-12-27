import fs from "node:fs";
import path from "node:path";
import React from "react";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  EMPTY_REVIEW_SCOPE,
  VALID_REVIEW_TABS,
  encodeReviewScopeToSearchParams,
  hasNarrowReviewScope,
  isValidReviewTab,
  parseReviewScopeFromSearchParams,
} from "@/features/review/model/review-scope";
import {
  fetchPracticeFsrsBentoAnalytics,
  type PracticeFsrsBentoResponse,
} from "@/features/review/transport/fsrs-bento-api";
import { SixMonthConsistencyHeatmap } from "@/features/review/components/SixMonthConsistencyHeatmap";
import { FsrsMemoryBentoSection } from "@/features/review/components/FsrsMemoryBentoSection";
import { ReviewWorkbenchShell } from "@/features/review/components/ReviewWorkbenchShell";

const mocks = vi.hoisted(() => ({
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  searchParamsString: "",
  fetchBento: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: mocks.routerPush,
    replace: mocks.routerReplace,
  }),
  usePathname: () => "/learning/practice",
  useSearchParams: () => new URLSearchParams(mocks.searchParamsString),
}));

vi.mock("@/hooks/useChatWorkspaces", () => ({
  useChatWorkspaces: () => ({
    workspaces: [{ workspace_id: "ws_math", display_name: "Math Workspace" }],
  }),
}));

vi.mock("@/lib/focus-revalidate", () => ({
  invalidateDedupedFetch: vi.fn(),
  subscribeFocusRevalidate: () => () => {},
}));

vi.mock("@/features/pedagogy/store/cognitive-profile-store", () => ({
  useCognitiveProfile: () => ({
    effectiveUiPreset: "standard",
  }),
}));

vi.mock("@/components/learning/LearningShell", () => ({
  LearningShell: ({
    children,
    action,
  }: {
    children: React.ReactNode;
    action?: React.ReactNode;
  }) => (
    <div data-testid="mock-learning-shell">
      <div>{action}</div>
      <div>{children}</div>
    </div>
  ),
  LearningErrorState: ({ message }: { message: string }) => (
    <div data-testid="mock-learning-error">{message}</div>
  ),
}));

vi.mock("@/components/learning/LibraryWorkspace", () => ({
  useLearningCreation: () => ({
    begin: vi.fn(),
    dialog: null,
  }),
}));

vi.mock("@/components/learning/create-request", () => ({
  useCreateRequest: vi.fn(),
}));

vi.mock("@/components/learning/practice/PracticeSession", () => ({
  PracticeSession: () => <div data-testid="mock-practice-session" />,
}));

vi.mock("@/shared/ui/useMenuPopover", () => ({
  useMenuPopover: () => ({ current: null }),
}));

vi.mock("@/lib/practice-api", () => ({
  getPracticeQueue: vi.fn().mockResolvedValue([]),
  getPracticeSummary: vi.fn().mockResolvedValue({
    total: 0,
    mistakes: 0,
    due: 0,
    overdue: 0,
    reviewed_today: 0,
    unseen_bank_total: 0,
    new_cards_per_day: 15,
    new_completed_today: 0,
    extra_new_today: 0,
    new_available: 0,
    new_throttled_by_reviews: false,
    next_due_at: null,
    day_end: 0,
    timezone: "UTC",
    avg_retrievability: 0,
    projected_retrievability: 0,
    exam_date: "",
    exam_source: "",
    days_to_exam: null,
    daily_budget: 20,
    desired_retention: 0.85,
  }),
  getUnifiedTodayQueue: vi.fn().mockResolvedValue(null),
  prepareDailySession: vi.fn().mockResolvedValue(null),
  updatePracticeStudyTarget: vi.fn(),
}));

vi.mock("@/lib/closed-loop-api", () => ({
  batchDecideStagedCards: vi.fn(),
  decideStagedCard: vi.fn(),
  fetchReviewReminderPrefs: vi.fn().mockResolvedValue(null),
  fetchStagedCards: vi.fn().mockResolvedValue({
    items: [],
    auto_enqueued_items: [],
    total: 0,
  }),
  syncReviewReminderCalendar: vi.fn(),
  undoAutoEnqueuedCard: vi.fn(),
  updateReviewReminderPrefs: vi.fn(),
}));

vi.mock("@/features/review/transport/review-workbench-api", () => ({
  getScopedPracticeQueue: vi.fn().mockResolvedValue([]),
  getScopedPracticeSummary: vi.fn().mockResolvedValue({
    total: 0,
    mistakes: 0,
    due: 0,
    overdue: 0,
    reviewed_today: 0,
    unseen_bank_total: 0,
    new_cards_per_day: 15,
    new_completed_today: 0,
    extra_new_today: 0,
    new_available: 0,
    new_throttled_by_reviews: false,
    next_due_at: null,
    day_end: 0,
    timezone: "UTC",
    avg_retrievability: 0,
    projected_retrievability: 0,
    exam_date: "",
    exam_source: "",
    days_to_exam: null,
    daily_budget: 20,
    desired_retention: 0.85,
  }),
  getSubjectsOverview: vi.fn().mockResolvedValue({
    timezone: "UTC",
    total_cards: 0,
    total_due: 0,
    total_overdue: 0,
    uncategorized_count: 0,
    backfill_pending: false,
    unavailable_workspaces: [],
    stem_groups: {},
    custom_subjects: [],
  }),
  getWorkbenchBootstrap: vi.fn().mockResolvedValue({
    subjects_overview: {
      timezone: "UTC",
      total_cards: 0,
      total_due: 0,
      total_overdue: 0,
      uncategorized_count: 0,
      backfill_pending: false,
      unavailable_workspaces: [],
      stem_groups: {},
      custom_subjects: [],
    },
    practice_summary: {
      total: 0,
      mistakes: 0,
      due: 0,
      overdue: 0,
      reviewed_today: 0,
      unseen_bank_total: 0,
      new_cards_per_day: 15,
      new_completed_today: 0,
      extra_new_today: 0,
      new_available: 0,
      new_throttled_by_reviews: false,
      next_due_at: null,
      day_end: 0,
      timezone: "UTC",
      avg_retrievability: 0,
      projected_retrievability: 0,
      exam_date: "",
      exam_source: "",
      days_to_exam: null,
      daily_budget: 20,
      desired_retention: 0.85,
    },
    staged_cards: { items: [], auto_enqueued_items: [], total: 0 },
    today_queue: null,
    pre_review_pitfall: null,
    reminder_prefs: null,
  }),
  invalidateReviewOverviewCache: vi.fn(),
  prepareScopedDailySession: vi.fn(),
  readCachedScopedPracticeSummary: () => undefined,
  readCachedSubjectsOverview: () => undefined,
  scopedPracticeSummaryCacheKey: () => "cache:summary",
}));

vi.mock("@/features/review/components/ReviewScopeTree", () => ({
  ReviewScopeTree: () => <aside data-testid="mock-review-scope-tree" />,
}));

vi.mock("@/features/review/components/TodayReviewTab", () => ({
  TodayReviewTab: () => <div data-testid="mock-today-review-tab" />,
}));

vi.mock("@/features/review/components/PracticeHistoryTimeline", () => ({
  PracticeHistoryTimeline: () => (
    <div data-testid="mock-practice-history-timeline" />
  ),
}));

vi.mock("@/features/calc-drill/components/Calc300Arena", () => ({
  Calc300Arena: (props: {
    initialLevel?: number | null;
    initialTrack?: "M1" | "M2" | "M3";
    onTrackChange?: (track: "M1" | "M2" | "M3") => void;
    directorSessionId?: string;
    directorItemId?: string;
    workspaceId?: string;
  }) => (
    <div
      data-testid="mock-calc300-arena"
      data-level={props.initialLevel ?? ""}
      data-track={props.initialTrack ?? ""}
      data-director={props.directorSessionId ?? ""}
      data-item={props.directorItemId ?? ""}
      data-workspace={props.workspaceId ?? ""}
    >
      <button
        type="button"
        data-testid="mock-calc-switch-m2"
        onClick={() => props.onTrackChange?.("M2")}
      >
        Switch M2
      </button>
    </div>
  ),
}));

vi.mock("@/features/calc-drill/components/CalcWeaknessRadar", () => ({
  CalcWeaknessRadar: (props: {
    track: "M1" | "M2" | "M3";
    onSelectLevel?: (levelNo: number) => void;
    workspaceId?: string;
  }) => (
    <div
      data-testid="mock-calc-weakness-radar"
      data-track={props.track}
      data-workspace={props.workspaceId ?? ""}
    >
      <button
        type="button"
        data-testid="mock-radar-select-42"
        onClick={() => props.onSelectLevel?.(42)}
      >
        Level 42
      </button>
    </div>
  ),
}));

function buildSampleBentoData(
  overrides: Partial<PracticeFsrsBentoResponse> = {},
): PracticeFsrsBentoResponse {
  const baseDate = new Date("2026-06-12T00:00:00Z");
  const heatmap180d = Array.from({ length: 180 }, (_, idx) => {
    const dt = new Date(baseDate.getTime() + idx * 86400 * 1000);
    const iso = dt.toISOString().slice(0, 10);
    const mod = idx % 5;
    return {
      date: iso,
      review_count: mod === 0 ? 0 : mod * 6,
      correct_count: mod === 0 ? 0 : mod * 5,
      intensity_level: mod,
    };
  });

  const forecast30d = Array.from({ length: 30 }, (_, idx) => {
    const dt = new Date("2026-12-08T00:00:00Z");
    dt.setUTCDate(dt.getUTCDate() + idx);
    return {
      date: dt.toISOString().slice(0, 10),
      mature_count: idx % 3 === 0 ? 5 : 2,
      consolidating_count: idx % 2 === 0 ? 4 : 3,
      total_count: (idx % 3 === 0 ? 5 : 2) + (idx % 2 === 0 ? 4 : 3),
    };
  });

  const weeklyRhythm7d = Array.from({ length: 7 }, (_, idx) => {
    const dt = new Date("2026-12-02T00:00:00Z");
    dt.setUTCDate(dt.getUTCDate() + idx);
    return {
      date: dt.toISOString().slice(0, 10),
      weekday_index: idx,
      review_count: idx + 3,
      estimated_minutes: (idx + 3) * 1.5,
    };
  });

  const retention12w = [
    { week_start: "2026-09-21", samples: 10, hits: 8, retention_pct: 80.0 },
    { week_start: "2026-09-28", samples: 1, hits: 1, retention_pct: null },
    { week_start: "2026-10-05", samples: 12, hits: 11, retention_pct: 91.7 },
    { week_start: "2026-10-12", samples: 8, hits: 7, retention_pct: 87.5 },
    { week_start: "2026-10-19", samples: 0, hits: 0, retention_pct: null },
    { week_start: "2026-10-26", samples: 10, hits: 9, retention_pct: 90.0 },
    { week_start: "2026-11-02", samples: 14, hits: 12, retention_pct: 85.7 },
    { week_start: "2026-11-09", samples: 10, hits: 8, retention_pct: 80.0 },
    { week_start: "2026-11-16", samples: 10, hits: 9, retention_pct: 90.0 },
    { week_start: "2026-11-23", samples: 11, hits: 10, retention_pct: 90.9 },
    { week_start: "2026-11-30", samples: 15, hits: 13, retention_pct: 86.7 },
    { week_start: "2026-12-07", samples: 10, hits: 9, retention_pct: 90.0 },
  ];

  const hourlyAccuracy24h = Array.from({ length: 24 }, (_, hour) => ({
    hour,
    samples: hour === 20 || hour === 9 ? 12 : hour === 3 ? 0 : 4,
    hits: hour === 20 ? 11 : hour === 9 ? 9 : hour === 3 ? 0 : 3,
    accuracy_pct:
      hour === 20 ? 91.7 : hour === 9 ? 75.0 : hour === 3 ? null : 75.0,
  }));

  return {
    timezone: "Asia/Shanghai",
    updated_at: 1796700000,
    target_retention_pct: 85.0,
    total_active_cards: 64,
    forecast_30d: forecast30d,
    maturity_buckets: [
      { tier: "new", count: 8, share_pct: 12.5 },
      { tier: "learning", count: 10, share_pct: 15.6 },
      { tier: "young", count: 16, share_pct: 25.0 },
      { tier: "mature", count: 20, share_pct: 31.3 },
      { tier: "mastered", count: 10, share_pct: 15.6 },
    ],
    retention_12w: retention12w,
    hourly_accuracy_24h: hourlyAccuracy24h,
    peak_hour: 20,
    heatmap_180d: heatmap180d,
    weekly_rhythm_7d: weeklyRhythm7d,
    active_days_180d: 144,
    current_streak_days: 12,
    ...overrides,
  };
}

function buildEmptyBentoData(): PracticeFsrsBentoResponse {
  const base = buildSampleBentoData();
  return {
    ...base,
    total_active_cards: 0,
    forecast_30d: base.forecast_30d.map((d) => ({
      ...d,
      mature_count: 0,
      consolidating_count: 0,
      total_count: 0,
    })),
    maturity_buckets: base.maturity_buckets.map((b) => ({
      ...b,
      count: 0,
      share_pct: 0,
    })),
    retention_12w: base.retention_12w.map((w) => ({
      ...w,
      samples: 0,
      hits: 0,
      retention_pct: null,
    })),
    hourly_accuracy_24h: base.hourly_accuracy_24h.map((h) => ({
      ...h,
      samples: 0,
      hits: 0,
      accuracy_pct: null,
    })),
    peak_hour: null,
    heatmap_180d: base.heatmap_180d.map((d) => ({
      ...d,
      review_count: 0,
      correct_count: 0,
      intensity_level: 0,
    })),
    weekly_rhythm_7d: base.weekly_rhythm_7d.map((w) => ({
      ...w,
      review_count: 0,
      estimated_minutes: 0,
    })),
    active_days_180d: 0,
    current_streak_days: 0,
  };
}

describe("E3 T4: Review Workbench calc300 tab, 2x2 Memory Bento & 6-month heatmap", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.searchParamsString = "";
    window.localStorage.clear();
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("validates a course track and preserves the assignment and workspace through drill navigation", () => {
    const url = new URLSearchParams("tab=calc300&track=M3&level=15&workspace=ws&director=d&item=i");
    const scope = parseReviewScopeFromSearchParams(url);
    expect(scope.calcTrack).toBe("M3");
    const encoded = encodeReviewScopeToSearchParams({ ...scope, calcTrack: "M2" });
    expect(Object.fromEntries(encoded)).toMatchObject({
      tab: "calc300", track: "M2", level: "15", workspace: "ws", director: "d", item: "i",
    });
    url.set("track", "M9");
    expect(parseReviewScopeFromSearchParams(url).calcTrack).toBeUndefined();
    expect(encodeReviewScopeToSearchParams({ ...scope, tab: "today" }, url).has("track")).toBe(false);
  });

  it("1) review-scope parses and serializes calc300, level, director, and item while staying backward-compatible", () => {
    expect(VALID_REVIEW_TABS).toContain("calc300");
    expect(isValidReviewTab("calc300")).toBe(true);
    expect(EMPTY_REVIEW_SCOPE.calcLevel).toBeNull();
    expect(EMPTY_REVIEW_SCOPE.directorSessionId).toBe("");
    expect(EMPTY_REVIEW_SCOPE.directorItemId).toBe("");

    const parsedCalc = parseReviewScopeFromSearchParams(
      new URLSearchParams("tab=calc300&level=27&director=dir_99&item=item_4&workspace=ws_math"),
    );
    expect(parsedCalc.tab).toBe("calc300");
    expect(parsedCalc.calcLevel).toBe(27);
    expect(parsedCalc.directorSessionId).toBe("dir_99");
    expect(parsedCalc.directorItemId).toBe("item_4");
    expect(parsedCalc.workspace).toBe("ws_math");
    expect(hasNarrowReviewScope(parsedCalc)).toBe(false);

    const encodedCalc = encodeReviewScopeToSearchParams(parsedCalc);
    expect(encodedCalc.get("tab")).toBe("calc300");
    expect(encodedCalc.get("level")).toBe("27");
    expect(encodedCalc.get("director")).toBe("dir_99");
    expect(encodedCalc.get("item")).toBe("item_4");
    expect(encodedCalc.get("workspace")).toBe("ws_math");

    // Backward compatibility with existing scopes
    const parsedLegacy = parseReviewScopeFromSearchParams(
      new URLSearchParams("course=c_101"),
    );
    expect(parsedLegacy.tab).toBe("bank");
    expect(parsedLegacy.courseId).toBe("c_101");
    expect(parsedLegacy.calcLevel).toBeNull();

    const encodedEmpty = encodeReviewScopeToSearchParams(EMPTY_REVIEW_SCOPE);
    expect(encodedEmpty.toString()).toBe("");
  });

  it("2) fsrs-bento-api fetches /api/question-notebook/practice/analytics/fsrs-bento with scoped query params", async () => {
    const sample = buildSampleBentoData();
    const fetchCalls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        fetchCalls.push(String(input));
        return new Response(JSON.stringify(sample), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }),
    );

    const res = await fetchPracticeFsrsBentoAnalytics({
      timezone: "Asia/Shanghai",
      allWorkspaces: false,
      subjectId: "u_calc",
      workspaceId: "ws_math",
    });

    expect(res.total_active_cards).toBe(64);
    expect(fetchCalls).toHaveLength(1);
    expect(fetchCalls[0]).toContain(
      "/api/question-notebook/practice/analytics/fsrs-bento",
    );
    expect(fetchCalls[0]).toContain("timezone=Asia%2FShanghai");
    expect(fetchCalls[0]).toContain("all_workspaces=false");
    expect(fetchCalls[0]).toContain("subject_id=u_calc");
    expect(fetchCalls[0]).toContain("dt_workspace=ws_math");
  });

  it("3) SixMonthConsistencyHeatmap renders 180-day 4-tier terracotta cells, streak/active badges, and 7-day rhythm without jargon", () => {
    const sample = buildSampleBentoData();
    const { container } = render(
      <SixMonthConsistencyHeatmap
        heatmap180d={sample.heatmap_180d}
        weeklyRhythm7d={sample.weekly_rhythm_7d}
        activeDays180d={sample.active_days_180d}
        currentStreakDays={sample.current_streak_days}
      />,
    );

    expect(screen.getByTestId("six-month-consistency-heatmap")).toBeInTheDocument();
    expect(screen.getByTestId("heatmap-active-days-badge").textContent).toContain("144");
    expect(screen.getByTestId("heatmap-streak-badge").textContent).toContain("12");
    expect(screen.getByTestId("heatmap-180d-grid")).toBeInTheDocument();
    expect(screen.getByTestId("weekly-rhythm-7d")).toBeInTheDocument();

    const firstCell = screen.getByTestId(`heatmap-cell-${sample.heatmap_180d[0].date}`);
    expect(firstCell).toHaveAttribute("data-intensity", "0");
    const tier4Cell = screen.getByTestId(`heatmap-cell-${sample.heatmap_180d[4].date}`);
    expect(tier4Cell).toHaveAttribute("data-intensity", "4");

    for (const day of sample.weekly_rhythm_7d) {
      expect(screen.getByTestId(`rhythm-bar-${day.date}`)).toBeInTheDocument();
    }

    const allText = container.textContent ?? "";
    expect(allText).not.toMatch(/\b(?:FSRS|FSRS-5|FSRS-6|BKT|KC)\b/i);
  });

  it("4) FsrsMemoryBentoSection renders 2x2 Bento charts, skips null retention weeks without faking 0%, highlights peak_hour, and hides jargon", async () => {
    const sample = buildSampleBentoData();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify(sample), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );

    const { container } = render(<FsrsMemoryBentoSection workspaceId="*" />);

    await screen.findByTestId("memory-bento-section");
    expect(screen.getByTestId("bento-forecast-30d")).toBeInTheDocument();
    expect(screen.getByTestId("bento-maturity-buckets")).toBeInTheDocument();
    expect(screen.getByTestId("bento-retention-12w")).toBeInTheDocument();
    expect(screen.getByTestId("bento-hourly-accuracy")).toBeInTheDocument();

    // 30-day forecast stacked bars (theme-adaptive semantic vars: --success mature vs --primary consolidating)
    const firstForecastDate = sample.forecast_30d[0].date;
    expect(screen.getByTestId(`forecast-mature-${firstForecastDate}`)).toHaveAttribute(
      "fill",
      "var(--success)",
    );
    expect(
      screen.getByTestId(`forecast-consolidating-${firstForecastDate}`),
    ).toHaveAttribute("fill", "var(--primary)");

    // 5-tier stability bars
    for (const tier of ["new", "learning", "young", "mature", "mastered"]) {
      expect(screen.getByTestId(`maturity-tier-${tier}`)).toBeInTheDocument();
    }

    // 12-week recall: dashed target line + blank null weeks (2026-09-28 and 2026-10-19)
    expect(screen.getByTestId("retention-target-line")).toHaveAttribute(
      "stroke",
      "var(--warning)",
    );
    expect(screen.getByTestId("retention-point-2026-09-21")).toBeInTheDocument();
    expect(screen.queryByTestId("retention-point-2026-09-28")).toBeNull();
    expect(screen.queryByTestId("retention-point-2026-10-19")).toBeNull();

    // 24-hour accuracy: peak_hour = 20 highlighted
    expect(screen.getByTestId("hourly-peak-badge").textContent).toContain("20:00");
    expect(screen.getByTestId("hourly-bar-20")).toHaveAttribute("data-peak", "true");
    expect(screen.getByTestId("hourly-bar-20")).toHaveAttribute("fill", "var(--success)");
    expect(screen.getByTestId("hourly-bar-9")).toHaveAttribute("data-peak", "false");

    // Zero internal jargon in student-facing DOM text
    const text = container.textContent ?? "";
    expect(text).not.toMatch(/\b(?:FSRS|FSRS-5|FSRS-6|BKT|KC)\b/i);
  });

  it("5) FsrsMemoryBentoSection renders a calm 1-line empty state when there are 0 active cards and 0 reviews", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify(buildEmptyBentoData()), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );

    render(<FsrsMemoryBentoSection workspaceId="*" />);
    const emptyEl = await screen.findByTestId("memory-bento-empty");
    expect(emptyEl).toBeInTheDocument();
    expect(screen.queryByTestId("bento-forecast-30d")).toBeNull();
    expect(emptyEl.textContent ?? "").not.toMatch(
      /\b(?:FSRS|FSRS-5|FSRS-6|BKT|KC)\b/i,
    );
  });

  it("6) ReviewWorkbenchShell switches to calc300 tab (wiring track & level) and history tab (Bento above timeline)", async () => {
    const sample = buildSampleBentoData();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/analytics/fsrs-bento")) {
          return new Response(JSON.stringify(sample), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response(JSON.stringify({}), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }),
    );

    mocks.searchParamsString = "tab=calc300&level=15&director=dir_abc&item=it_1";

    render(<ReviewWorkbenchShell />);

    const calcTabBtn = screen.getByTestId("review-tab-calc300");
    expect(calcTabBtn).toHaveAttribute("aria-selected", "true");

    const arena = await screen.findByTestId("mock-calc300-arena");
    const radar = await screen.findByTestId("mock-calc-weakness-radar");
    expect(arena).toHaveAttribute("data-level", "15");
    expect(arena).toHaveAttribute("data-track", "M1");
    expect(arena).toHaveAttribute("data-director", "dir_abc");
    expect(arena).toHaveAttribute("data-item", "it_1");
    expect(radar).toHaveAttribute("data-track", "M1");

    // Switching track in Arena updates CalcWeaknessRadar track prop
    fireEvent.click(screen.getByTestId("mock-calc-switch-m2"));
    await waitFor(() => {
      expect(screen.getByTestId("mock-calc-weakness-radar")).toHaveAttribute(
        "data-track",
        "M2",
      );
    });

    expect(mocks.routerReplace).toHaveBeenCalledWith(
      expect.stringContaining("track=M2"),
      { scroll: false },
    );
    // Clicking level in Radar updates URL and Arena initialLevel
    fireEvent.click(screen.getByTestId("mock-radar-select-42"));
    await waitFor(() => {
      expect(screen.getByTestId("mock-calc300-arena")).toHaveAttribute(
        "data-level",
        "42",
      );
      expect(mocks.routerReplace).toHaveBeenCalledWith(
        expect.stringContaining("level=42"),
        { scroll: false },
      );
    });

    // Switch to History tab -> renders FsrsMemoryBentoSection above PracticeHistoryTimeline
    fireEvent.click(screen.getByTestId("review-tab-history"));
    const bentoEl = await screen.findByTestId("memory-bento-section");
    const timelineEl = await screen.findByTestId("mock-practice-history-timeline");
    expect(
      bentoEl.compareDocumentPosition(timelineEl) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("7) enforces strict TS/TSX/CSS hygiene and zero student-facing jargon across all T4 owned files", () => {
    const webRoot = path.resolve(__dirname, "..", "..");
    const ownedFiles = [
      "features/review/model/review-scope.ts",
      "features/review/transport/fsrs-bento-api.ts",
      "features/review/components/SixMonthConsistencyHeatmap.tsx",
      "features/review/components/FsrsMemoryBentoSection.tsx",
      "features/review/components/ReviewWorkbenchShell.tsx",
    ];

    const paletteRe =
      /\b(?:bg|text|border|ring|fill|stroke|from|via|to|divide|outline|shadow)-(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)-\d{2,3}\b/;
    const mutedOpacityRe = /\btext-muted-foreground\/(?:[0-6]?\d|7[0-5])\b/;
    const cssVarAlphaRe = /\bbg-\[var\(--[^\]]+\)\]\/\d+/;

    for (const rel of ownedFiles) {
      const content = fs.readFileSync(path.join(webRoot, rel), "utf8");
      expect(content, `${rel} must not use dark:`).not.toMatch(/\bdark:/);
      expect(content, `${rel} must not use transition-all`).not.toMatch(
        /\btransition-all\b/,
      );
      expect(content, `${rel} must not use #FFDD00`).not.toMatch(/#FFDD00/i);
      expect(content, `${rel} must not use as any`).not.toMatch(/\bas any\b/);
      expect(content, `${rel} must not use @ts-ignore`).not.toMatch(/@ts-ignore/);
      expect(content, `${rel} must not use @ts-expect-error`).not.toMatch(
        /@ts-expect-error/,
      );
      expect(content, `${rel} must not use tiny text`).not.toMatch(
        /\btext-\[(?:9|10|11)(?:\.\d+)?px\]/,
      );
      expect(content, `${rel} must not use bare role="dialog"`).not.toMatch(
        /role=["']dialog["']/,
      );
      expect(content, `${rel} must not use bare role="tooltip"`).not.toMatch(
        /role=["']tooltip["']/,
      );
      expect(content, `${rel} must not use Tailwind palette classes`).not.toMatch(
        paletteRe,
      );
      expect(content, `${rel} must not use low-opacity muted text`).not.toMatch(
        mutedOpacityRe,
      );
      expect(content, `${rel} must not use bg-[var(--...)]/alpha`).not.toMatch(
        cssVarAlphaRe,
      );
    }

    // Check student-facing copy inside new visual components has zero FSRS/BKT/KC literals
    for (const rel of [
      "features/review/components/SixMonthConsistencyHeatmap.tsx",
      "features/review/components/FsrsMemoryBentoSection.tsx",
    ]) {
      const content = fs.readFileSync(path.join(webRoot, rel), "utf8");
      const stringLiterals = [...content.matchAll(/(["'`])(?:\\.|(?!\1).)*\1/g)].map(
        (m) => m[0],
      );
      for (const lit of stringLiterals) {
        expect(lit, `${rel} literal ${lit} must not expose jargon`).not.toMatch(
          /\b(?:FSRS|FSRS-5|FSRS-6|BKT|KC)\b/,
        );
      }
    }
  });
});
