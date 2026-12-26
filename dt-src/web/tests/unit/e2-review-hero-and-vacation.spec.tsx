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
import type { PracticeSummary, UnifiedTodayQueue } from "@/lib/practice-api";
import {
  resumeFromPracticeVacation,
  setPracticeVacationMode,
} from "@/features/review/transport/vacation-api";
import { VacationProtectionSheet } from "@/features/review/components/VacationProtectionSheet";
import { TodayReviewTab, type TodayReviewTabProps } from "@/features/review/components/TodayReviewTab";
import { ExamTriageAndLeechPanel } from "@/components/learning/practice/ExamTriageAndLeechPanel";

const mocks = vi.hoisted(() => ({
  analyzeExamTriage: vi.fn(),
  fetchCardInboxOverview: vi.fn(),
  applyExamBleedingStop: vi.fn(),
  buildExamCramQueue: vi.fn(),
  suspendLeechCard: vi.fn(),
}));

vi.mock("@/features/director/components/GuidedDailyDirectorCard", () => ({
  GuidedDailyDirectorCard: (props: {
    subjectId?: string;
    workspaceId?: string;
    compact?: boolean;
  }) => (
    <div
      data-testid="mock-guided-director-card"
      data-subject={props.subjectId ?? ""}
      data-workspace={props.workspaceId ?? ""}
      data-compact={String(Boolean(props.compact))}
    />
  ),
}));

vi.mock("@/components/learning/AmbientAutopilotStrip", () => ({
  AmbientAutopilotStrip: () => <div data-testid="mock-ambient-autopilot" />,
}));

vi.mock("@/components/learning/practice/CuratedPacksAndRetentionStrip", () => ({
  CuratedPacksAndRetentionStrip: () => <div data-testid="mock-curated-packs" />,
}));

vi.mock("@/lib/notifications", () => ({
  notify: vi.fn(),
}));

vi.mock("@/lib/r82-batch1-api", () => ({
  analyzeExamTriage: (...args: unknown[]) => mocks.analyzeExamTriage(...args),
  fetchCardInboxOverview: (...args: unknown[]) => mocks.fetchCardInboxOverview(...args),
  applyExamBleedingStop: (...args: unknown[]) => mocks.applyExamBleedingStop(...args),
  buildExamCramQueue: (...args: unknown[]) => mocks.buildExamCramQueue(...args),
  suspendLeechCard: (...args: unknown[]) => mocks.suspendLeechCard(...args),
  splitLeechCard: vi.fn(),
  commitLeechSplit: vi.fn(),
}));

function makeSummary(overrides: Partial<PracticeSummary> = {}): PracticeSummary {
  return {
    total: 120,
    mistakes: 18,
    due: 12,
    overdue: 4,
    reviewed_today: 4,
    unseen_bank_total: 40,
    new_cards_per_day: 15,
    new_completed_today: 0,
    extra_new_today: 0,
    new_available: 10,
    new_throttled_by_reviews: false,
    next_due_at: null,
    day_end: 1790000000,
    timezone: "UTC",
    avg_retrievability: 0.84,
    projected_retrievability: 0.91,
    reviewed_due_count: 8,
    reviewed_due_retrievability: 0.76,
    exam_date: "2026-12-20",
    exam_source: "mastery_path",
    days_to_exam: 12,
    daily_budget: 20,
    desired_retention: 0.85,
    safe_dr_clamped: true,
    vacation_active: false,
    vacation_start_date: null,
    vacation_until: null,
    vacation_days: null,
    vacation_daily_cap: 0,
    vacation_note: "",
    vacation_suppressed_due_count: 0,
    needs_post_vacation_ramp: false,
    ...overrides,
  };
}

function makeUnifiedQueue(overrides: Partial<UnifiedTodayQueue> = {}): UnifiedTodayQueue {
  return {
    total_due: 12,
    daily_budget: 20,
    new_available: 10,
    unseen_bank_total: 40,
    estimated_minutes: 9,
    breakdown: { practice: 10, mastery: 2, sprint: 0 },
    items: [],
    kc_mastery_summary: [],
    ...overrides,
  } as UnifiedTodayQueue;
}

function makeTodayTabProps(
  overrides: Partial<TodayReviewTabProps> = {},
): TodayReviewTabProps {
  return {
    scope: "*",
    workspaces: [{ workspace_id: "ws_calc", display_name: "Calculus" }],
    summary: makeSummary(),
    unifiedQueue: makeUnifiedQueue(),
    stagedInbox: null,
    visibleStagedItems: [],
    visibleAutoEnqueuedItems: [],
    stagedBusy: null,
    reminderPrefs: {
      enabled: false,
      reminder_time: "20:00",
      asked_once: true,
      timezone: "UTC",
      calendar_event_id: "",
      updated_at: 0,
    },
    reminderTimeDraft: "20:00",
    setReminderTimeDraft: vi.fn(),
    reminderOpen: false,
    setReminderOpen: vi.fn(),
    reminderBusy: false,
    onSaveReminder: vi.fn(),
    onSyncReminderCalendar: vi.fn(),
    targetOpen: false,
    onToggleTarget: vi.fn(),
    examDateDraft: "2026-12-20",
    setExamDateDraft: vi.fn(),
    budgetDraft: 20,
    setBudgetDraft: vi.fn(),
    newPerDayDraft: 15,
    setNewPerDayDraft: vi.fn(),
    savingTarget: false,
    boostingNew: false,
    onSaveStudyTarget: vi.fn(),
    onBoostExtraNew: vi.fn(),
    onDecideStaged: vi.fn(),
    onBatchStaged: vi.fn(),
    onUndoAutoEnqueued: vi.fn(),
    onChangeWorkspaceScope: vi.fn(),
    onStart: vi.fn(),
    onStartIds: vi.fn(),
    onOpenImport: vi.fn(),
    onRefresh: vi.fn(),
    onSetNotice: vi.fn(),
    starting: false,
    revision: 0,
    isFocusedStudySurface: false,
    isResearchStudioSurface: false,
    hasNarrowTaxonomyScope: false,
    practiceMode: "interleaved",
    onChangePracticeMode: vi.fn(),
    ...overrides,
  };
}

describe("E2 T4: TodayReviewTab Hero, Honest-R Vacation Protection & Unified Exam Date", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("separates due cards from measured recall and hides mastery priors", () => {
    const fresh = makeSummary({
      total: 1, mistakes: 0, due: 1, overdue: 0, reviewed_today: 0,
      avg_retrievability: 1, projected_retrievability: 1,
      reviewed_due_count: 0, reviewed_due_retrievability: null,
    });
    const concept = {
      kc_id: "spacing", label: "Spaced practice", card_count: 1, due_count: 1,
      status: "in_progress", verified_attempts: 0, avg_retrievability: 1,
      p_mastery: 0.25, next_review_at: null,
    };
    const queue = makeUnifiedQueue({ total_due: 1, kc_mastery_summary: [concept] });
    const mount = (summary: PracticeSummary, unifiedQueue = queue) => (
      <TodayReviewTab {...makeTodayTabProps({ summary, unifiedQueue })} />
    );
    const { rerender } = render(mount(fresh));
    expect(screen.getByTestId("review-fsrs-forecast").textContent).not.toContain("%");
    const pills = screen.getByTestId("kc-mastery-pills");
    expect(pills).toHaveTextContent("Spaced practice");
    expect(pills.textContent).not.toContain("25%");
    // An older server only provided the scheduling prior.
    rerender(mount({ ...fresh, reviewed_due_count: undefined, reviewed_due_retrievability: undefined }));
    expect(screen.getByTestId("review-fsrs-forecast").textContent).not.toContain("%");
    rerender(mount(makeSummary(), {
      ...queue, kc_mastery_summary: [{ ...concept, verified_attempts: 2, p_mastery: 0.57 }],
    }));
    const forecast = screen.getByTestId("review-fsrs-forecast");
    expect(forecast).toHaveTextContent("76%");
    expect(forecast).toHaveTextContent("8");
    expect(forecast.textContent).not.toMatch(/84%|91%/);
    expect(screen.getByTestId("kc-mastery-pills")).toHaveTextContent("57%");
    rerender(mount({ ...fresh, reviewed_due_count: 1, reviewed_due_retrievability: 0 }));
    expect(screen.getByTestId("review-fsrs-forecast")).toHaveTextContent("0%");
    rerender(mount({ ...fresh, vacation_active: true, due: 0 }));
    expect(screen.queryByTestId("review-fsrs-forecast")).toBeNull();
  });

  it("records a single reviewed item once, without an unrelated award or default recall", async () => {
    const summary = makeSummary({
      total: 1, reviewed_today: 1, due: 0, overdue: 0, mistakes: 0,
      day_end: Date.UTC(2026, 11, 26, 16) / 1000, timezone: "Asia/Shanghai",
      avg_retrievability: 1, projected_retrievability: 1,
      reviewed_due_count: 0, reviewed_due_retrievability: null,
    });
    render(<TodayReviewTab {...makeTodayTabProps({ summary })} />);
    const receipt = await screen.findByTestId("letterpress-study-receipt-card");
    expect(receipt).toHaveTextContent("2026-12-26");
    expect(receipt.textContent).not.toMatch(/0140|拉格朗日|Mean Value Theorem|50%/);
    expect(screen.queryByTestId("letterpress-metric-retention")).toBeNull();
    expect(screen.queryByTestId("letterpress-kp-stamp")).toBeNull();
    expect(screen.getByTestId("letterpress-metric-reviewed")).toHaveTextContent(/1\s*card$/);
    expect(screen.getByTestId("letterpress-metric-due")).toHaveTextContent(/0\s*cards$/);
    expect(screen.getByTestId("letterpress-bar-other").closest("li")).toHaveTextContent("1 (100%)");
    expect(screen.getByTestId("letterpress-bar-flagged").closest("li")).toHaveTextContent("0 (0%)");
  });

  it("vacation-api sends typed POST payloads to /study-target/vacation and /resume with workspace scoping", async () => {
    const calls: Array<{ url: string; method: string; body: Record<string, unknown> }> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
        calls.push({ url, method: init?.method || "GET", body });
        if (url.includes("/study-target/vacation/resume")) {
          return new Response(
            JSON.stringify({
              ok: true,
              vacation_active: false,
              needs_post_vacation_ramp: false,
              rescheduled_count: 14,
              kept_today: 12,
              spread_days: 4,
              per_day_counts: { "2026-12-09": 5, "2026-12-10": 5, "2026-12-11": 4 },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return new Response(
          JSON.stringify({
            vacation_active: true,
            vacation_start_date: "2026-12-08",
            vacation_until: "2026-12-15",
            vacation_days: 7,
            vacation_daily_cap: 0,
            vacation_note: "Trip",
            needs_post_vacation_ramp: false,
            timezone: "UTC",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }),
    );

    const enabled = await setPracticeVacationMode(
      { days: 7, daily_cap: 0, note: "Trip" },
      "ws_calc",
    );
    expect(enabled.vacation_active).toBe(true);
    expect(enabled.vacation_until).toBe("2026-12-15");
    expect(calls[0].method).toBe("POST");
    expect(calls[0].url).toContain("/api/question-notebook/practice/study-target/vacation");
    expect(calls[0].url).toContain("dt_workspace=ws_calc");
    expect(calls[0].body).toMatchObject({ days: 7, daily_cap: 0, note: "Trip" });

    const resumed = await resumeFromPracticeVacation(
      { spread_days: 4, keep_today: 12 },
      "*",
    );
    expect(resumed.ok).toBe(true);
    expect(resumed.rescheduled_count).toBe(14);
    expect(calls[1].method).toBe("POST");
    expect(calls[1].url).toContain("/api/question-notebook/practice/study-target/vacation/resume");
    expect(calls[1].url).toContain("dt_workspace=");
    expect(calls[1].body).toMatchObject({ spread_days: 4, keep_today: 12 });
  });

  it("gives an empty study set a next step instead of a zero-minute assignment", () => {
    render(
      <TodayReviewTab
        {...makeTodayTabProps({
          summary: makeSummary({
            total: 0, due: 0, overdue: 0, reviewed_today: 0,
            new_available: 0, unseen_bank_total: 0, fire_saved_reviews_7d: 0,
          }),
          unifiedQueue: makeUnifiedQueue({ total_due: 0, new_available: 0 }),
        })}
      />,
    );
    expect(screen.getByTestId("review-hero-remaining-summary").textContent)
      .toBe("No questions to review yet");
    expect(screen.getByText(/Import your own questions/)).toBeInTheDocument();
    expect(screen.queryByTestId("review-fire-saved-pill")).toBeNull();
  });

  it("renders decluttered TodayReviewTab Hero with lazy director, ProgressRing, 45s/q estimate, 3 action tiers + customize & vacation toggle", async () => {
    const onStart = vi.fn();
    render(
      <TodayReviewTab
        {...makeTodayTabProps({
          scope: "ws_calc",
          activeSubjectId: "u_calc",
          summary: makeSummary({ due: 12, reviewed_today: 4, daily_budget: 20, safe_dr_clamped: true }),
          unifiedQueue: makeUnifiedQueue({ total_due: 28 }),
          onStart,
        })}
      />,
    );

    const director = await screen.findByTestId("mock-guided-director-card");
    expect(director).toHaveAttribute("data-subject", "u_calc");
    expect(director).toHaveAttribute("data-workspace", "ws_calc");
    expect(director).toHaveAttribute("data-compact", "true");

    // 28 due capped at daily_budget 20 => 20 remaining, 45s * 20 / 60 = 15 min, backlogPool = 8
    const summaryEl = screen.getByTestId("review-hero-remaining-summary");
    expect(summaryEl.textContent).toContain("20");
    expect(summaryEl.textContent).toContain("15");
    // reviewed_today = 4, total = 4 + 20 = 24 => 17%
    expect(screen.getByText("17")).toBeInTheDocument();

    expect(screen.getByTestId("review-backlog-pool-pill")).toBeInTheDocument();
    expect(screen.getByTestId("review-fsrs-forecast")).toBeInTheDocument();
    expect(screen.getByTestId("review-new-quota-pill")).toBeInTheDocument();
    expect(screen.getByTestId("boost-extra-new-btn")).toBeInTheDocument();
    expect(screen.getByTestId("review-safe-dr-clamped-tag")).toBeInTheDocument();
    expect(screen.getByTestId("study-target-toggle")).toBeInTheDocument();
    expect(screen.getByTestId("review-reminder-pill")).toBeInTheDocument();
    expect(screen.getByTestId("vacation-mode-toggle")).toBeInTheDocument();
    expect(screen.getByTestId("unified-today-queue-strip")).toBeInTheDocument();
    expect(screen.getByTestId("review-planning-health-drawer")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("start-daily-learning-btn"));
    expect(onStart).toHaveBeenCalledWith();

    fireEvent.click(screen.getByTestId("start-quick-5min-btn"));
    expect(onStart).toHaveBeenCalledWith("ws_calc", 7, false);
  });

  it("shows warm-sand vacation banner with zero red-ink overdue count and supports early smooth resume", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/study-target/vacation/resume")) {
        return new Response(
          JSON.stringify({
            ok: true,
            vacation_active: false,
            needs_post_vacation_ramp: false,
            rescheduled_count: 9,
            kept_today: 15,
            spread_days: 3,
            per_day_counts: { "2026-12-09": 3, "2026-12-10": 3, "2026-12-11": 3 },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    const onRefresh = vi.fn();
    const onSetNotice = vi.fn();
    const onStart = vi.fn();

    render(
      <TodayReviewTab
        {...makeTodayTabProps({
          summary: makeSummary({
            due: 0,
            overdue: 0,
            new_available: 0,
            vacation_active: true,
            vacation_start_date: "2026-12-08",
            vacation_until: "2026-12-15",
            vacation_days: 7,
            vacation_daily_cap: 0,
            vacation_suppressed_due_count: 14,
          }),
          unifiedQueue: makeUnifiedQueue({ total_due: 14 }),
          onRefresh,
          onSetNotice,
          onStart,
        })}
      />,
    );

    const banner = await screen.findByTestId("vacation-active-banner");
    expect(banner).toBeInTheDocument();
    expect(banner).toHaveAttribute("role", "status");
    expect(banner.textContent).toContain("14");
    expect(screen.queryByTestId("review-backlog-pool-pill")).toBeNull();
    expect(screen.queryByTestId("review-new-quota-pill")).toBeNull();
    expect(screen.getByTestId("review-hero-remaining-summary").textContent).toContain("0");

    // Light 5 min passes allowManualOverride=true during active vacation
    fireEvent.click(screen.getByTestId("start-quick-5min-btn"));
    expect(onStart).toHaveBeenCalledWith("*", 7, true);

    fireEvent.click(screen.getByTestId("vacation-banner-resume-btn"));
    await waitFor(() => {
      expect(onRefresh).toHaveBeenCalledTimes(1);
      expect(onSetNotice).toHaveBeenCalledTimes(1);
      expect(screen.getByTestId("vacation-banner-resume-btn")).not.toBeDisabled();
    });
  });

  it("VacationProtectionSheet configures preset days, WarmSelect daily cap, note, and resume ramp", async () => {
    const requests: Array<{ url: string; body: Record<string, unknown> }> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
        requests.push({ url, body });
        return new Response(
          JSON.stringify({
            vacation_active: true,
            vacation_start_date: "2026-12-08",
            vacation_until: "2026-12-22",
            vacation_days: 14,
            vacation_daily_cap: 5,
            vacation_note: "Winter break",
            needs_post_vacation_ramp: false,
            timezone: "UTC",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }),
    );

    const onClose = vi.fn();
    const onUpdated = vi.fn();
    const onSetNotice = vi.fn();

    render(
      <VacationProtectionSheet
        open
        onClose={onClose}
        scope="ws_calc"
        summary={makeSummary({ needs_post_vacation_ramp: true, vacation_suppressed_due_count: 6 })}
        onUpdated={onUpdated}
        onSetNotice={onSetNotice}
      />,
    );

    expect(await screen.findByTestId("vacation-protection-sheet")).toBeInTheDocument();
    expect(screen.getByTestId("vacation-honest-recall-hint")).toBeInTheDocument();
    expect(screen.getByTestId("vacation-sheet-status-strip")).toBeInTheDocument();
    expect(screen.getByTestId("vacation-resume-ramp-btn")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("vacation-preset-14"));
    fireEvent.change(screen.getByTestId("vacation-note-input"), {
      target: { value: "Winter break" },
    });

    // Select daily cap 5 using WarmSelect (no native <select>)
    fireEvent.click(screen.getByTestId("vacation-daily-cap-select"));
    fireEvent.click(await screen.findByRole("option", { name: /\b5\b/ }));

    fireEvent.click(screen.getByTestId("vacation-save-btn"));
    await waitFor(() => {
      expect(requests).toHaveLength(1);
      expect(requests[0].url).toContain("/study-target/vacation");
      expect(requests[0].body).toMatchObject({
        days: 14,
        daily_cap: 5,
        note: "Winter break",
      });
      expect(onUpdated).toHaveBeenCalledTimes(1);
      expect(onClose).toHaveBeenCalledTimes(1);
      expect(screen.getByTestId("vacation-save-btn")).not.toBeDisabled();
    });
  });

  it("ExamTriageAndLeechPanel ignores dt.examTriage.prefs localStorage and reads/writes backend study-target", async () => {
    window.localStorage.setItem(
      "dt.examTriage.prefs",
      JSON.stringify({ examDate: "2099-01-01", dailyMinutes: 45 }),
    );
    mocks.fetchCardInboxOverview.mockResolvedValue({
      pending_count: 0,
      today_active_count: 2,
      daily_soft_cap: 25,
      over_daily_soft_cap: false,
      advisory: "",
      leech_count: 0,
      leeches: [],
    });
    mocks.analyzeExamTriage.mockResolvedValue({
      exam_date: "2026-12-22",
      days_left: 14,
      avg_exam_readiness_pct: 78,
      counts: { critical: 2, at_risk: 3, safe: 20, high_risk_total: 5 },
      workload: { required_daily_minutes: 20, overload_ratio: 0.7, focus_cram_limit: 10 },
      actions: [],
      zero_token: true,
    });

    const putPayloads: Array<Record<string, unknown>> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.includes("/api/question-notebook/practice/study-target") && init?.method === "PUT") {
          const body = JSON.parse(String(init.body)) as Record<string, unknown>;
          putPayloads.push(body);
          return new Response(
            JSON.stringify({
              exam_date: body.exam_date,
              exam_source: "manual",
              days_to_exam: 12,
              daily_budget: 20,
              desired_retention: 0.85,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return new Response(
          JSON.stringify({
            exam_date: "2026-12-22",
            exam_source: "mastery_path",
            days_to_exam: 14,
            daily_budget: 20,
            desired_retention: 0.85,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }),
    );

    const onChanged = vi.fn();
    render(<ExamTriageAndLeechPanel onChanged={onChanged} />);

    // Hydrates from backend study-target ("2026-12-22"), NOT localStorage ("2099-01-01")
    const toggle = await screen.findByTestId("exam-triage-toggle");
    fireEvent.click(toggle);

    const dateInput = screen.getByTestId("exam-triage-date-input") as HTMLInputElement;
    expect(dateInput.value).toBe("2026-12-22");

    fireEvent.change(dateInput, { target: { value: "2026-12-20" } });
    await waitFor(() => {
      expect(putPayloads.some((p) => p.exam_date === "2026-12-20")).toBe(true);
      expect(onChanged).toHaveBeenCalled();
      expect(mocks.analyzeExamTriage).toHaveBeenCalledTimes(2);
    });

    // LocalStorage was never overwritten with 2026-12-20
    expect(window.localStorage.getItem("dt.examTriage.prefs")).not.toContain("2026-12-20");
  });

  it("enforces R1.5 TS/TSX/CSS hygiene redlines across all T4 modified/new source files", () => {
    const webRoot = path.resolve(__dirname, "..", "..");
    const files = [
      "lib/practice-api.ts",
      "features/review/transport/vacation-api.ts",
      "features/review/components/VacationProtectionSheet.tsx",
      "features/review/components/TodayReviewTab.tsx",
      "features/review/components/ReviewWorkbenchShell.tsx",
      "components/learning/practice/ExamTriageAndLeechPanel.tsx",
    ];
    for (const rel of files) {
      const content = fs.readFileSync(path.join(webRoot, rel), "utf8");
      expect(content, `${rel} must not use dark:`).not.toMatch(/\bdark:/);
      expect(content, `${rel} must not use transition-all`).not.toMatch(/\btransition-all\b/);
      expect(content, `${rel} must not use #FFDD00`).not.toMatch(/#FFDD00/i);
      expect(content, `${rel} must not use as any`).not.toMatch(/\bas any\b/);
      expect(content, `${rel} must not use @ts-ignore`).not.toMatch(/@ts-ignore/);
      expect(content, `${rel} must not use @ts-expect-error`).not.toMatch(/@ts-expect-error/);
      expect(content, `${rel} must not use tiny text-[9/10/11px]`).not.toMatch(/\btext-\[(?:9|10|11)px\]/);
      expect(content, `${rel} must not use bare fixed inset-0`).not.toMatch(/\bfixed inset-0\b/);
      expect(content, `${rel} must not use bare role="dialog"`).not.toMatch(/role=["']dialog["']/);
      expect(content, `${rel} must not use bare role="tooltip"`).not.toMatch(/role=["']tooltip["']/);
    }

    const sheetContent = fs.readFileSync(
      path.join(webRoot, "features/review/components/VacationProtectionSheet.tsx"),
      "utf8",
    );
    expect(sheetContent).not.toMatch(/<select\b/);

    const triageContent = fs.readFileSync(
      path.join(webRoot, "components/learning/practice/ExamTriageAndLeechPanel.tsx"),
      "utf8",
    );
    expect(triageContent).not.toContain("dt.examTriage.prefs");
  });
});
