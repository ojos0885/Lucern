import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FsrsAdvancedSchedulingPanel } from "@/components/learning/practice/insights/FsrsAdvancedSchedulingPanel";
import { ImageOcclusionReviewCard } from "@/components/learning/practice/ImageOcclusionReviewCard";
import { CbmConfidenceBar } from "@/components/learning/practice/session/CbmConfidenceBar";
import AnswerModeMenu from "@/components/chat/home/AnswerModeMenu";
import UsageSettingsSection from "@/features/settings/sections/UsageSettingsSection";
import { useModelSetupAccess } from "@/hooks/useModelSetupAccess";
import { fetchAuthStatus, invalidateAuthStatusCache } from "@/lib/auth";
import { prepareIframeHtml } from "@/lib/iframe-html";
import * as practiceApi from "@/lib/practice-api";
import { filterChoiceOptionEntries } from "@/lib/practice-source-clean";
import { browserStorage } from "@/shared/storage";
import {
  DATA_SAVER_STORAGE_KEY,
  readDataSaverMode,
  writeDataSaverMode,
} from "@/shared/storage/data-saver";

const usageMocks = vi.hoisted(() => ({
  fetchUsageStatistics: vi.fn(),
  push: vi.fn(),
  search: "",
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, vars?: Record<string, unknown>) =>
      vars
        ? `${key}:${JSON.stringify(vars)}`
        : key,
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

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: usageMocks.push }),
  useSearchParams: () => new URLSearchParams(usageMocks.search),
}));

vi.mock("@/lib/personas-api", () => ({
  listPersonas: async () => [],
}));

vi.mock("@/lib/usage-statistics", async (original) => ({
  ...(await original<object>()),
  fetchUsageStatistics: usageMocks.fetchUsageStatistics,
}));

vi.mock("@/components/settings/LearningBilling", () => ({ default: () => null }));
vi.mock("@/components/settings/StudyDuration", () => ({ default: () => null }));
vi.mock("@/components/settings/shared", () => ({
  SettingsPageHeader: ({ title }: { title: string }) => <h1>{title}</h1>,
}));

vi.mock("@/lib/practice-api", async (original) => ({
  ...(await original<typeof practiceApi>()),
  updateFsrsEasyDays: vi.fn(),
  scheduleFsrsBreak: vi.fn(),
  disperseFsrsSiblings: vi.fn(),
  remedyFsrsHardMisuse: vi.fn(),
  undoFsrsHardMisuse: vi.fn(),
}));

function localTodayKey(): string {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

describe("v1.2.1 B2 FSRS Advanced Scheduling, BYOK Data Saver & Sandbox CSP", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    browserStorage.removeRaw("local", DATA_SAVER_STORAGE_KEY);
    usageMocks.search = "";
  });

  it("keeps FSRS advanced scheduling collapsed by default and wires all 5 typed endpoints", async () => {
    vi.mocked(practiceApi.updateFsrsEasyDays).mockResolvedValue({
      ok: true,
      dry_run: true,
      apply_result: { rescheduled_count: 4 },
    } as unknown as practiceApi.FsrsOperationResponse);
    vi.mocked(practiceApi.scheduleFsrsBreak)
      .mockResolvedValueOnce({ ok: true, dry_run: true, migrated_count: 6 } as unknown as practiceApi.FsrsOperationResponse)
      .mockResolvedValueOnce({ ok: true, dry_run: false, migrated_count: 6 } as unknown as practiceApi.FsrsOperationResponse);
    vi.mocked(practiceApi.disperseFsrsSiblings).mockResolvedValue({
      ok: true,
      dry_run: true,
      groups_processed: 2,
      moved_count: 3,
    } as unknown as practiceApi.FsrsOperationResponse);
    vi.mocked(practiceApi.remedyFsrsHardMisuse)
      .mockResolvedValueOnce({
        ok: true,
        dry_run: true,
        affected_event_count: 9,
        affected_card_count: 5,
      } as unknown as practiceApi.FsrsOperationResponse)
      .mockResolvedValueOnce({
        ok: true,
        dry_run: false,
        batch_id: "remedy_abc123",
        affected_event_count: 9,
        affected_card_count: 5,
      } as unknown as practiceApi.FsrsOperationResponse);
    vi.mocked(practiceApi.undoFsrsHardMisuse).mockResolvedValue({
      ok: true,
      dry_run: false,
      restored_event_count: 9,
    } as unknown as practiceApi.FsrsOperationResponse);

    const onChanged = vi.fn();
    const profile: practiceApi.PersonalizedFsrsProfile = {
      active: false,
      valid_reviews: 120,
      min_reviews_required: 400,
      default_holdout_log_loss: null,
      personalized_holdout_log_loss: null,
      fitted_at: null,
      weights: [],
      easy_days: {
        weekday_weights: [1, 1, 1, 1, 1, 0.5, 0.5],
        specific_dates: [],
        active: true,
      },
      hard_misuse_drift: {
        detected: true,
        severity: "high",
        recommended_window: { start_ts: 1700000000, end_ts: 1701000000 },
        reason_en: "Hard misuse drift detected.",
        reason_zh: "检测到 Hard 误用漂移。",
      },
    };

    render(
      <FsrsAdvancedSchedulingPanel
        profile={profile}
        workspaceId="ws_demo"
        onProfileChanged={onChanged}
      />,
    );

    const drawer = screen.getByTestId("fsrs-advanced-scheduling-drawer") as HTMLDetailsElement;
    expect(drawer.open).toBe(false);
    expect(screen.queryByTestId("fsrs-easy-days-section")).toBeNull();

    // Open collapsible drawer
    drawer.open = true;
    fireEvent(drawer, new Event("toggle"));
    expect(await screen.findByTestId("fsrs-easy-days-section")).toBeVisible();

    // 1. Easy Days: toggle Saturday (0.5 -> 0) and preview
    fireEvent.click(screen.getByTestId("fsrs-easy-day-5"));
    fireEvent.click(screen.getByTestId("fsrs-easy-days-preview-btn"));
    await waitFor(() => {
      expect(practiceApi.updateFsrsEasyDays).toHaveBeenCalledWith(
        expect.objectContaining({
          weekday_weights: [1, 1, 1, 1, 1, 0, 0.5],
          apply_now: true,
          dry_run: true,
        }),
        "ws_demo",
      );
    });
    expect(screen.getByTestId("fsrs-easy-days-status").textContent).toContain("4");

    // 2. Schedule Break: Apply disabled until dry_run preview runs
    const breakApply = screen.getByTestId("fsrs-break-apply-btn") as HTMLButtonElement;
    expect(breakApply.disabled).toBe(true);
    fireEvent.click(screen.getByTestId("fsrs-break-preview-btn"));
    await waitFor(() => expect(breakApply.disabled).toBe(false));
    fireEvent.click(breakApply);
    await waitFor(() => {
      expect(practiceApi.scheduleFsrsBreak).toHaveBeenLastCalledWith(
        expect.objectContaining({ break_days: 3, spread_days: 7, dry_run: false }),
        "ws_demo",
      );
    });

    // 3. Disperse Siblings preview
    fireEvent.click(screen.getByTestId("fsrs-disperse-preview-btn"));
    await waitFor(() => {
      expect(practiceApi.disperseFsrsSiblings).toHaveBeenCalledWith(
        { dry_run: true },
        "ws_demo",
      );
    });

    // 4 & 5. Hard Remedy preview -> apply -> undo with batch_id (undo button hidden before apply)
    expect(screen.queryByTestId("fsrs-hard-remedy-undo-btn")).toBeNull();
    const remedyApply = screen.getByTestId("fsrs-hard-remedy-apply-btn") as HTMLButtonElement;
    expect(remedyApply.disabled).toBe(true);
    fireEvent.click(screen.getByTestId("fsrs-hard-remedy-preview-btn"));
    await waitFor(() => expect(remedyApply.disabled).toBe(false));
    fireEvent.click(remedyApply);
    await waitFor(() => {
      expect(practiceApi.remedyFsrsHardMisuse).toHaveBeenLastCalledWith(
        expect.objectContaining({
          start_ts: 1700000000,
          end_ts: 1701000000,
          dry_run: false,
        }),
        "ws_demo",
      );
    });
    fireEvent.click(await screen.findByTestId("fsrs-hard-remedy-undo-btn"));
    await waitFor(() => {
      expect(practiceApi.undoFsrsHardMisuse).toHaveBeenCalledWith(
        { batch_id: "remedy_abc123" },
        "ws_demo",
      );
    });
    expect(onChanged).toHaveBeenCalled();
  });

  it("keeps Hard-Misuse Remedy Undo accessible after reload via latest_undoable_batch_id", async () => {
    vi.mocked(practiceApi.undoFsrsHardMisuse).mockResolvedValue({
      ok: true,
      dry_run: false,
      restored_event_count: 15,
    } as unknown as practiceApi.FsrsOperationResponse);

    const profileAfterReload: practiceApi.PersonalizedFsrsProfile = {
      active: false,
      valid_reviews: 40,
      min_reviews_required: 400,
      default_holdout_log_loss: null,
      personalized_holdout_log_loss: null,
      fitted_at: null,
      weights: [],
      easy_days: { weekday_weights: [1, 1, 1, 1, 1, 1, 1], specific_dates: [], active: false },
      hard_misuse_drift: {
        detected: false,
        severity: "none",
        reason_en: "No drift detected.",
        latest_undoable_batch_id: "remedy_persisted_99",
      },
    };

    render(<FsrsAdvancedSchedulingPanel profile={profileAfterReload} workspaceId="ws_demo" />);
    const drawer = screen.getByTestId("fsrs-advanced-scheduling-drawer") as HTMLDetailsElement;
    drawer.open = true;
    fireEvent(drawer, new Event("toggle"));

    const section = await screen.findByTestId("fsrs-hard-remedy-section");
    expect(section).toHaveTextContent("fsrsAdvanced.remedyUndoAvailableHint");
    expect(section).not.toHaveTextContent("No drift detected.");
    expect(screen.queryByTestId("fsrs-hard-remedy-apply-btn")).toBeNull();

    fireEvent.click(screen.getByTestId("fsrs-hard-remedy-undo-btn"));
    await waitFor(() => {
      expect(practiceApi.undoFsrsHardMisuse).toHaveBeenCalledWith(
        { batch_id: "remedy_persisted_99" },
        "ws_demo",
      );
    });
  });

  it("hides Hard-Misuse Remedy section when drift is not detected", async () => {
    const profile: practiceApi.PersonalizedFsrsProfile = {
      active: false,
      valid_reviews: 10,
      min_reviews_required: 400,
      default_holdout_log_loss: null,
      personalized_holdout_log_loss: null,
      fitted_at: null,
      weights: [],
      easy_days: { weekday_weights: [1, 1, 1, 1, 1, 1, 1], specific_dates: [], active: false },
      hard_misuse_drift: { detected: false, severity: "none" },
    };
    render(<FsrsAdvancedSchedulingPanel profile={profile} />);
    const drawer = screen.getByTestId("fsrs-advanced-scheduling-drawer") as HTMLDetailsElement;
    drawer.open = true;
    fireEvent(drawer, new Event("toggle"));
    await screen.findByTestId("fsrs-easy-days-section");
    expect(screen.queryByTestId("fsrs-hard-remedy-section")).toBeNull();
  });

  it("persists BYOK data_saver_mode via browserStorage and displays today usage in secondary menu and settings", async () => {
    const today = localTodayKey();
    const year = new Date().getFullYear();
    usageMocks.fetchUsageStatistics.mockResolvedValue({
      year,
      timezone: "UTC",
      totals: {
        total_tokens: 1234,
        prompt_tokens: 1000,
        completion_tokens: 234,
        total_calls: 3,
      },
      days: [{ date: today, total_tokens: 1234, total_calls: 3, turns: 2, tracked_turns: 2 }],
      models: [],
      active_days: 1,
      sessions: 1,
      turns: 2,
      tracked_turns: 2,
      updated_at: 1700000000,
      unresolved_calls: 0,
    });

    expect(readDataSaverMode()).toBe(false);
    render(<AnswerModeMenu placement="down" />);
    fireEvent.click(screen.getByRole("button", { name: /Preferences/ }));

    expect(await screen.findByTestId("data-saver-today-usage")).toHaveTextContent("1,234");
    fireEvent.click(screen.getByRole("option", { name: /dataSaver\.toggleTitle/ }));
    expect(readDataSaverMode()).toBe(true);
    expect(browserStorage.readRaw("local", DATA_SAVER_STORAGE_KEY)).toBe("1");

    // Settings usage section reflects persisted toggle and reuses existing usage payload without polling
    const callsBefore = usageMocks.fetchUsageStatistics.mock.calls.length;
    render(<UsageSettingsSection />);
    const toggle = await screen.findByTestId("usage-data-saver-toggle");
    expect(toggle).toHaveAttribute("aria-checked", "true");
    expect(await screen.findByTestId("usage-today-summary")).toHaveTextContent("1,234");
    expect(usageMocks.fetchUsageStatistics.mock.calls.length).toBe(callsBefore + 1);

    fireEvent.click(toggle);
    expect(readDataSaverMode()).toBe(false);
    writeDataSaverMode(false);
  });

  it("enforces strict offline connect-src 'none' CSP BEFORE any <head> script/link on kit and non-kit HTML", () => {
    const nonKit = prepareIframeHtml(
      '<!doctype html><html><head>' +
        '<meta http-equiv="&#67;ontent-Security-Policy" content="default-src *">' +
        '<script src="https://cdn.example.com/x.js"></script>' +
        '<script>fetch("http://127.0.0.1:8001/api/settings");</script>' +
        '</head><body><p>hi</p></body></html>',
    );
    expect(nonKit).toContain("data-dt-sandbox-csp");
    expect(nonKit).toContain("default-src 'none'");
    expect(nonKit).toContain("connect-src 'none'");
    expect(nonKit).not.toContain("default-src *");
    expect(nonKit).not.toContain("data-lucern-csp");
    expect(nonKit.indexOf("data-dt-sandbox-csp")).toBeLessThan(
      nonKit.indexOf("cdn.example.com/x.js"),
    );
    expect(nonKit.indexOf("data-dt-sandbox-csp")).toBeLessThan(
      nonKit.indexOf("http://127.0.0.1:8001/api/settings"),
    );

    const kit = prepareIframeHtml(
      '<!doctype html><html data-register="blueprint"><head>' +
        '<script>fetch("http://127.0.0.1:8001/api/settings");</script>' +
        '</head><body><svg><circle r="5"/></svg></body></html>',
    );
    expect(kit).toContain("data-lucern-csp");
    expect(kit.indexOf("data-lucern-csp")).toBeLessThan(
      kit.indexOf("http://127.0.0.1:8001/api/settings"),
    );

    const beforeHead = prepareIframeHtml(
      '<!doctype html><script>fetch("http://127.0.0.1:8001/early");</script><html><head></head><body>ok</body></html>',
    );
    expect(beforeHead.indexOf("data-dt-sandbox-csp")).toBeLessThan(
      beforeHead.indexOf("http://127.0.0.1:8001/early"),
    );
  });

  it("filters occlusion metadata out of choice options and resets mask peeks across consecutive occlusion cards", () => {
    const filtered = filterChoiceOptionEntries({
      A: "Option A",
      __lucern_image_occlusion__: { image_data_url: "data:image/png;base64,AAA", boxes: [] },
      __tarn_image_occlusion__: { image_data_url: "data:image/png;base64,BBB", boxes: [] },
    });
    expect(filtered).toEqual([["A", "Option A"]]);

    const card1 = {
      image_data_url: "data:image/png;base64,AAA",
      boxes: [{ id: "b1", x0: 0.1, y0: 0.1, x1: 0.4, y1: 0.4, label: "Alpha" }],
      active_box_id: "b1",
      mode: "hide_all_guess_one" as const,
    };
    const card2 = {
      image_data_url: "data:image/png;base64,BBB",
      boxes: [{ id: "b1", x0: 0.2, y0: 0.2, x1: 0.5, y1: 0.5, label: "Beta" }],
      active_box_id: "b1",
      mode: "hide_all_guess_one" as const,
    };
    const { rerender } = render(<ImageOcclusionReviewCard occlusion={card1} revealed={false} />);
    const mask1 = screen.getByTestId("occlusion-mask-b1");
    expect(mask1).toHaveTextContent("?");
    fireEvent.click(mask1);
    expect(mask1).toHaveAttribute("aria-label", "Alpha");

    // Switching to card2 must reset peek state even when box id "b1" matches
    rerender(<ImageOcclusionReviewCard occlusion={card2} revealed={false} />);
    const mask2 = screen.getByTestId("occlusion-mask-b1");
    expect(mask2).toHaveTextContent("?");
    expect(mask2).not.toHaveAttribute("aria-label", "Beta");
  });

  it("grants model setup admin access for local single-user principal while blocking revoked or child profiles", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    function AccessProbe() {
      const access = useModelSetupAccess();
      return <div data-testid="access-probe">{JSON.stringify(access)}</div>;
    }

    let unmountProbe: (() => void) | null = null;
    try {
      invalidateAuthStatusCache();
      fetchSpy.mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            enabled: false,
            authenticated: true,
            user_id: "default",
            username: "local",
            role: "admin",
            is_admin: true,
            preset: "standard",
            family_profiles_enabled: false,
            active_family_profile_id: "default",
            family_profiles: [],
            guardian_pin_set: false,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );
      const rendered = render(<AccessProbe />);
      unmountProbe = rendered.unmount;
      await act(async () => {
        await fetchAuthStatus({ force: true });
      });
      await waitFor(() => {
        expect(screen.getByTestId("access-probe").textContent).toBe(
          JSON.stringify({ owner: "local:default", admin: true }),
        );
      });

      // Child local profile with learning_policy MUST NOT get model setup access
      await act(async () => {
        invalidateAuthStatusCache();
        fetchSpy.mockResolvedValueOnce(
          new Response(
            JSON.stringify({
              enabled: false,
              authenticated: true,
              user_id: "kid_1",
              username: "kid",
              role: "user",
              is_admin: false,
              preset: "learner",
              family_profiles_enabled: true,
              active_family_profile_id: "kid_1",
              family_profiles: [],
              guardian_pin_set: true,
              learning_policy: {
                age_band: "junior",
                locked_persona: "tutor",
                allowed_capabilities: ["chat"],
                default_capability: "chat",
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
        await fetchAuthStatus({ force: true });
      });
      await waitFor(() => {
        expect(screen.getByTestId("access-probe").textContent).toBe("null");
      });
    } finally {
      unmountProbe?.();
      fetchSpy.mockRestore();
      invalidateAuthStatusCache();
    }
  });

  it("blocks CbmConfidenceBar Alt+1/2/3 hotkeys while StepBranchDrawer top-layer overlay is open", () => {
    const onChange = vi.fn();
    render(
      <div>
        <CbmConfidenceBar value={null} onChange={onChange} enableHotkeys />
        <aside role="dialog" data-testid="step-branch-drawer">
          <input data-testid="drawer-input" />
        </aside>
      </div>,
    );
    fireEvent.keyDown(window, { key: "1", code: "Digit1", altKey: true });
    expect(onChange).not.toHaveBeenCalled();

    // Remove overlay -> Alt+1 works cleanly again
    screen.getByTestId("step-branch-drawer").remove();
    fireEvent.keyDown(window, { key: "1", code: "Digit1", altKey: true });
    expect(onChange).toHaveBeenCalledWith("certain");
  });
});
