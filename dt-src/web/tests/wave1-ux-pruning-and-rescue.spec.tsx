import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  smoothOverdueBacklog: vi.fn(),
  apiFetch: vi.fn(),
  push: vi.fn(),
  replace: vi.fn(),
  redirect: vi.fn(),
  router: { push: vi.fn(), replace: vi.fn() },
  searchParams: new URLSearchParams(),
  t: (key: string, opts?: Record<string, unknown>) =>
    typeof opts?.defaultValue === "string"
      ? opts.defaultValue
      : opts
        ? `${key}:${JSON.stringify(opts)}`
        : key,
  i18n: { language: "zh" },
  learningIndex: {
    sources: {
      mastery: [],
      books: [],
      reading: [],
      watching: [],
      sessions: [],
      loaded: true,
    },
  },
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: mocks.t,
    i18n: mocks.i18n,
  }),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => mocks.router,
  usePathname: () => "/learning/practice",
  useSearchParams: () => mocks.searchParams,
  redirect: (...args: unknown[]) => mocks.redirect(...args),
}));

vi.mock("@/hooks/useAuthStatus", () => ({
  useAuthStatus: () => ({ learningPolicy: null, enabled: false }),
}));

vi.mock("@/hooks/useModules", () => ({
  useModules: () => ({ available: () => true }),
}));

vi.mock("@/features/capabilities/useCapabilityCatalog", () => ({
  useCapabilityFilter: () => () => true,
}));

vi.mock("@/hooks/useLearningIndex", () => ({
  useLearningIndex: () => mocks.learningIndex,
}));

vi.mock("@/lib/workspaces-api", () => ({
  listWorkspaces: vi.fn().mockResolvedValue([]),
}));

vi.mock("@/lib/practice-export-api", async () => {
  const actual = await vi.importActual<Record<string, unknown>>("@/lib/practice-export-api");
  return {
    ...actual,
    smoothOverdueBacklog: (...args: unknown[]) => mocks.smoothOverdueBacklog(...args),
  };
});

vi.mock("@/lib/api", () => ({
  apiUrl: (p: string) => p,
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
}));

vi.mock("@/features/settings/store/SettingsStore", () => ({
  useSettings: () => ({ applying: false, draftRevision: 0 }),
}));

vi.mock("@/features/settings/store/useStagedSettings", async () => {
  const React = await import("react");
  return {
    useStagedSettings: (_key: string, live: unknown, setLive: (v: unknown) => void) => {
      const [local, setLocal] = React.useState(live);
      React.useEffect(() => {
        setLocal(live);
      }, [live]);
      return [
        local,
        (updater: unknown) => {
          const next = typeof updater === "function" ? (updater as (v: unknown) => unknown)(local) : updater;
          setLocal(next);
          setLive(next);
        },
      ];
    },
  };
});

vi.mock("@/features/settings/sections/ImageDescriptionModelSetting", () => ({
  ImageDescriptionModelSetting: () => <div data-testid="mock-image-desc" />,
}));

vi.mock("@/components/settings/MinerUEngineSettings", () => ({
  MinerUEngineSettings: () => <div data-testid="mock-mineru-dev-panel">MinerU Dev Panel</div>,
}));

vi.mock("@/features/director/components/GuidedDailyDirectorCard", () => ({
  GuidedDailyDirectorCard: () => <div data-testid="mock-director" />,
}));

vi.mock("@/components/learning/AmbientAutopilotStrip", () => ({
  AmbientAutopilotStrip: () => <div data-testid="mock-autopilot" />,
}));

import { TodayReviewTab, type TodayReviewTabProps } from "@/features/review/components/TodayReviewTab";
import DocumentParsingSettingsPage from "@/features/settings/sections/DocumentParsingSettingsSection";
import { CommandPalette } from "@/components/sidebar/CommandPalette";
import CoWriterPage from "@/app/(workspace)/co-writer/page";
import CoWriterDocPage from "@/app/(workspace)/co-writer/[docId]/page";

function buildTodayProps(overrides: Partial<TodayReviewTabProps> = {}): TodayReviewTabProps {
  return {
    scope: "ws-main",
    workspaces: [{ workspace_id: "ws-main", display_name: "Default" }],
    summary: {
      total: 80,
      mistakes: 12,
      due: 42,
      overdue: 42,
      reviewed_today: 2,
      next_due_at: null,
      day_end: 1000,
      timezone: "UTC",
      daily_budget: 20,
      avg_retrievability: 0.72,
      projected_retrievability: 0.88,
    },
    unifiedQueue: null,
    stagedInbox: null,
    visibleStagedItems: [],
    visibleAutoEnqueuedItems: [],
    stagedBusy: null,
    reminderPrefs: {
      enabled: false,
      reminder_time: "20:00",
      asked_once: false,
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
    examDateDraft: "",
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

describe("Wave 1 UX Pruning & Overdue Rescue Surfacing", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.apiFetch.mockResolvedValue({
      ok: true,
      json: async () => ({}),
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("pins overdue >=30 smooth rescue above Today's review hero and moves reminder opt-in below hero", async () => {
    mocks.smoothOverdueBacklog.mockResolvedValueOnce({
      ok: true,
      rescheduled_count: 27,
      kept_today: 15,
      spread_days: 3,
      total_overdue_before: 42,
      preserved_fsrs_stability: true,
      day_distribution: { "+1d": 9, "+2d": 9, "+3d": 9 },
    });
    const onRefresh = vi.fn();
    const onSetNotice = vi.fn();

    render(<TodayReviewTab {...buildTodayProps({ onRefresh, onSetNotice })} />);

    const rescueCard = screen.getByTestId("today-overdue-rescue-card");
    const heroHeading = screen.getByRole("heading", { name: "Today's review" });
    const reminderBanner = screen.getByTestId("review-reminder-optin-banner");

    // Overdue rescue sits above Today's review; low-urgency reminder opt-in sits below it
    expect(
      rescueCard.compareDocumentPosition(heroHeading) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      heroHeading.compareDocumentPosition(reminderBanner) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();

    fireEvent.click(screen.getByTestId("today-smooth-3d-btn"));
    await waitFor(() =>
      expect(mocks.smoothOverdueBacklog).toHaveBeenCalledWith(
        expect.objectContaining({ spread_days: 3, keep_today: 15 }),
        "ws-main",
      ),
    );
    expect(onSetNotice).toHaveBeenCalledTimes(1);
    expect(onRefresh).toHaveBeenCalledTimes(1);
  });

  it("hides top overdue rescue when due/overdue < 30 or during vacation mode", () => {
    const { rerender } = render(
      <TodayReviewTab
        {...buildTodayProps({
          summary: {
            total: 40,
            mistakes: 4,
            due: 12,
            overdue: 12,
            reviewed_today: 0,
            next_due_at: null,
            day_end: 1000,
            timezone: "UTC",
            daily_budget: 20,
          },
        })}
      />,
    );
    expect(screen.queryByTestId("today-overdue-rescue-card")).toBeNull();

    rerender(
      <TodayReviewTab
        {...buildTodayProps({
          summary: {
            total: 80,
            mistakes: 12,
            due: 45,
            overdue: 45,
            reviewed_today: 0,
            next_due_at: null,
            day_end: 1000,
            timezone: "UTC",
            daily_budget: 20,
            vacation_active: true,
          },
        })}
      />,
    );
    expect(screen.queryByTestId("today-overdue-rescue-card")).toBeNull();
  });

  it("folds MinerU developer parameters closed by default when engine is ready, and auto-opens if unavailable", async () => {
    mocks.apiFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        engine: "mineru",
        image_description_model: null,
        engines: { mineru: {} },
        available_engines: [
          { id: "text_only", name: "Text-only", description: "", needs_local_models: false, available: true },
          { id: "mineru", name: "MinerU", description: "", needs_local_models: true, available: true },
        ],
        readiness: {},
        installable: ["mineru"],
        mineru: { api_token_set: false },
      }),
    });

    const { unmount } = render(<DocumentParsingSettingsPage />);
    const foldReady = (await screen.findByTestId("parsing-engine-params-fold")) as HTMLDetailsElement;
    expect(foldReady.open).toBe(false);
    unmount();

    mocks.apiFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        engine: "mineru",
        image_description_model: null,
        engines: { mineru: {} },
        available_engines: [
          { id: "text_only", name: "Text-only", description: "", needs_local_models: false, available: true },
          { id: "mineru", name: "MinerU", description: "", needs_local_models: true, available: false },
        ],
        readiness: {},
        installable: ["mineru"],
        mineru: { api_token_set: false },
      }),
    });

    render(<DocumentParsingSettingsPage />);
    const foldMissing = (await screen.findByTestId("parsing-engine-params-fold")) as HTMLDetailsElement;
    expect(foldMissing.open).toBe(true);
  });

  it("excludes retired Co-Writer from CommandPalette navigation results and redirects legacy Co-Writer routes to /notebooks", () => {
    render(
      <CommandPalette
        open
        onClose={vi.fn()}
        allowedSurfaces={null}
        sessions={[]}
        onNewChat={vi.fn()}
      />,
    );
    const input = screen.getByRole("combobox");
    fireEvent.change(input, { target: { value: "co-writer" } });
    expect(screen.queryByText("Co-Writer")).toBeNull();

    CoWriterPage();
    CoWriterDocPage();
    expect(mocks.redirect).toHaveBeenNthCalledWith(1, "/notebooks");
    expect(mocks.redirect).toHaveBeenNthCalledWith(2, "/notebooks");
  });
});
