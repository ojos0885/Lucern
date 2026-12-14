import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FsrsAdvancedSchedulingPanel } from "@/components/learning/practice/insights/FsrsAdvancedSchedulingPanel";
import { TodayReviewTab } from "@/features/review/components/TodayReviewTab";
import * as practiceApi from "@/lib/practice-api";
import * as practiceExportApi from "@/lib/practice-export-api";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, vars?: Record<string, unknown>) =>
      vars ? `${key}:${JSON.stringify(vars)}` : key,
    i18n: { language: "en", resolvedLanguage: "en" },
  }),
}));

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    prefetch: _prefetch,
    ...props
  }: {
    href: string;
    children: React.ReactNode;
    prefetch?: boolean;
  }) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

vi.mock("next/dynamic", () => ({
  default: () => () => null,
}));

vi.mock("@/hooks/useSubjectFocusScope", () => ({
  useSubjectFocusScope: () => ({ isScoped: false, subjectId: undefined }),
}));

vi.mock("@/features/review/hooks/useNextCardPrefetch", () => ({
  practicePrefetchQueue: () => ({ ids: [], workspaces: [] }),
  useNextCardPrefetch: () => undefined,
}));

function makeTodayProps(overrides: Partial<React.ComponentProps<typeof TodayReviewTab>> = {}) {
  return {
    scope: "ws_demo",
    workspaces: [],
    summary: {
      total: 80,
      due: 45,
      overdue: 45,
      reviewed_today: 0,
      daily_budget: 20,
      new_cards_per_day: 15,
      new_available: 10,
      desired_retention: 0.9,
    } as React.ComponentProps<typeof TodayReviewTab>["summary"],
    unifiedQueue: null,
    stagedInbox: null,
    visibleStagedItems: [],
    visibleAutoEnqueuedItems: [],
    stagedBusy: null as string | null,
    reminderPrefs: null,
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
    onOpenExport: vi.fn(),
    onRefresh: vi.fn(),
    onSetNotice: vi.fn(),
    starting: false,
    roundLimit: undefined,
    revision: 0,
    isFocusedStudySurface: false,
    isResearchStudioSurface: false,
    hasNarrowTaxonomyScope: false,
    practiceMode: "interleaved" as const,
    onChangePracticeMode: vi.fn(),
    ...overrides,
  };
}

describe("v1.2.5 7-30d retention guard (15-card guilt-free restart & post-exam low-maintenance)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("smooths excess overdue backlog over 5 days and immediately starts a 15-card restart session", async () => {
    const smoothSpy = vi
      .spyOn(practiceExportApi, "smoothOverdueBacklog")
      .mockResolvedValue({
        rescheduled_count: 30,
        kept_today: 15,
        spread_days: 5,
      } as Awaited<ReturnType<typeof practiceExportApi.smoothOverdueBacklog>>);

    const props = makeTodayProps();
    render(<TodayReviewTab {...props} />);

    expect(screen.queryByTestId("low-maintenance-active-banner")).toBeNull();
    const restartBtn = screen.getByTestId("today-rescue-15-start-btn");
    fireEvent.click(restartBtn);

    await waitFor(() => {
      expect(smoothSpy).toHaveBeenCalledWith(
        expect.objectContaining({ spread_days: 5, keep_today: 15 }),
        "ws_demo",
      );
      expect(props.onRefresh).toHaveBeenCalledTimes(1);
      expect(props.onStart).toHaveBeenCalledWith("ws_demo", 15, false);
    });
  });

  it("switches to 75% post-exam low-maintenance mode from study-target editor and restores 90% from active banner", async () => {
    const updateSpy = vi
      .spyOn(practiceApi, "updatePracticeStudyTarget")
      .mockResolvedValue({} as Awaited<ReturnType<typeof practiceApi.updatePracticeStudyTarget>>);

    const props = makeTodayProps({ targetOpen: true });
    const { rerender } = render(<TodayReviewTab {...props} />);

    fireEvent.click(screen.getByTestId("study-target-low-maintenance-btn"));
    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(
        { desired_retention: 0.75, new_cards_per_day: 0, exam_date: "" },
        "ws_demo",
      );
      expect(props.setExamDateDraft).toHaveBeenCalledWith("");
      expect(props.setNewPerDayDraft).toHaveBeenCalledWith(0);
      expect(props.onRefresh).toHaveBeenCalledTimes(1);
    });

    const activeProps = makeTodayProps({
      summary: {
        ...props.summary!,
        overdue: 4,
        due: 4,
        desired_retention: 0.75,
        new_cards_per_day: 0,
      },
    });
    rerender(<TodayReviewTab {...activeProps} />);

    expect(screen.getByTestId("low-maintenance-active-banner")).toBeTruthy();
    fireEvent.click(screen.getByTestId("low-maintenance-restore-btn"));
    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(
        { desired_retention: 0.9, new_cards_per_day: 15 },
        "ws_demo",
      );
      expect(activeProps.setNewPerDayDraft).toHaveBeenCalledWith(15);
      expect(activeProps.onRefresh).toHaveBeenCalledTimes(1);
    });
  });

  it("loads desired_retention lazily only when FsrsAdvancedSchedulingPanel opens and toggles 75% <-> 90%", async () => {
    const getTargetSpy = vi
      .spyOn(practiceApi, "getPracticeStudyTarget")
      .mockResolvedValue({
        desired_retention: 0.9,
      } as Awaited<ReturnType<typeof practiceApi.getPracticeStudyTarget>>);
    const updateSpy = vi
      .spyOn(practiceApi, "updatePracticeStudyTarget")
      .mockResolvedValue({} as Awaited<ReturnType<typeof practiceApi.updatePracticeStudyTarget>>);
    const onProfileChanged = vi.fn();

    render(
      <FsrsAdvancedSchedulingPanel
        profile={{} as practiceApi.PersonalizedFsrsProfile}
        workspaceId="ws_demo"
        onProfileChanged={onProfileChanged}
      />,
    );

    expect(getTargetSpy).not.toHaveBeenCalled();

    const drawer = screen.getByTestId("fsrs-advanced-scheduling-drawer") as HTMLDetailsElement;
    drawer.open = true;
    fireEvent(drawer, new Event("toggle"));

    await waitFor(() => {
      expect(getTargetSpy).toHaveBeenCalledWith("ws_demo");
      expect(screen.getByTestId("fsrs-low-maintenance-toggle-btn")).toBeTruthy();
    });

    fireEvent.click(screen.getByTestId("fsrs-low-maintenance-toggle-btn"));
    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(
        { desired_retention: 0.75, new_cards_per_day: 0, exam_date: "" },
        "ws_demo",
      );
      expect(onProfileChanged).toHaveBeenCalledTimes(1);
    });

    fireEvent.click(screen.getByTestId("fsrs-low-maintenance-toggle-btn"));
    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(
        { desired_retention: 0.9, new_cards_per_day: 15 },
        "ws_demo",
      );
      expect(onProfileChanged).toHaveBeenCalledTimes(2);
    });
  });
});
