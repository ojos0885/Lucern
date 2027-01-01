import { act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ChatFollowPill } from "@/components/chat/home/ChatFollowPill";
import { useChatAutoScroll } from "@/hooks/useChatAutoScroll";
import VisualizationViewer from "@/components/visualize/VisualizationViewer";
import { InlineVisualCard } from "@/components/visualize/InlineVisualCard";
import { ReviewScopeTree } from "@/features/review/components/ReviewScopeTree";
import { EMPTY_REVIEW_SCOPE } from "@/features/review/model/review-scope";
import {
  setSubjectFocusScope,
  SUBJECT_FOCUS_ALL,
  useSubjectFocusScope,
} from "@/hooks/useSubjectFocusScope";
import AboutSettingsPage from "@/features/settings/sections/AboutSettingsSection";
import type {
  AppUpdateStatus,
  DesktopUpdateCapabilities,
  DesktopUpdateState,
} from "@/lib/app-update";
import type { VisualizeCanvasResult } from "@/lib/visualize-types";

const mockApiFetch = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({
  apiFetch: mockApiFetch,
  apiUrl: (url: string) => url,
}));
vi.mock("@/features/settings/store/SettingsStore", () => ({
  useSettings: () => ({ draftRevision: 0 }),
}));
vi.mock("@/features/settings/store/useStagedSettings", () => ({
  useStagedSettings: () => [{ enabled: true }, vi.fn()],
}));
vi.mock("@/features/settings/sections/BetaHealthExportCard", () => ({
  BetaHealthExportCard: () => null,
}));
vi.mock("react-i18next", () => {
  const t = (key: string, opts?: { defaultValue?: string }) => opts?.defaultValue ?? key;
  return { useTranslation: () => ({ t, i18n: { language: "zh" } }) };
});
vi.mock("@/components/ui/ConfirmDialog", () => ({
  ConfirmDialog: () => null,
}));

function makeHtmlVisualResult(title = "Lagrange MVT"): VisualizeCanvasResult {
  return {
    schema_version: "deeptutor.visualization/v1",
    response: "",
    render_type: "html",
    renderer: {
      id: "html",
      version: "1.0.0",
      target: "native",
      native_renderer: "html",
      entry_url: "",
    },
    payload: { format: "text/html", data: "<div>Lagrange chart</div>" },
    presentation: {
      title,
      description: "",
      alt_text: "",
      aspect_ratio: "",
    },
    interaction: { events: [] },
    fallback: {},
    code: { language: "html", content: "<div>Lagrange chart</div>" },
    analysis: {
      render_type: "html",
      description: "",
      data_description: "",
      chart_type: "html",
      visual_elements: [],
      rationale: "",
    },
    review: { optimized_code: "", changed: false, review_notes: "" },
  };
}

function AutoScrollHarness() {
  const { containerRef, handleScroll, isScrolledAway } = useChatAutoScroll({
    hasMessages: true,
    isStreaming: false,
    composerHeight: 120,
    messageCount: 2,
  });
  return (
    <div>
      <div
        ref={containerRef}
        data-testid="scroll-root"
        onScroll={handleScroll}
      />
      <span data-testid="scrolled-away-flag">
        {isScrolledAway ? "yes" : "no"}
      </span>
    </div>
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  mockApiFetch.mockReset();
  setSubjectFocusScope(SUBJECT_FOCUS_ALL);
});

describe("v1.2.7 base UI regressions (P1-C, P1-D, P1-E sticky, updater ENOSPC)", () => {
  it("P1-C: ChatFollowPill docks in-flow without absolute overlay classes", () => {
    const onJump = vi.fn();
    const { container } = render(
      <ChatFollowPill isStreaming={false} onJumpToBottom={onJump} />,
    );
    const dock = container.querySelector('[data-follow-pill-dock="true"]');
    expect(dock).not.toBeNull();
    expect(dock?.className).not.toContain("absolute");
    expect(dock?.className).toContain("shrink-0");
    fireEvent.click(container.querySelector('[data-follow-pill="true"]')!);
    expect(onJump).toHaveBeenCalledTimes(1);
  });

  it("P1-C: useChatAutoScroll waits until >160px away from bottom before showing follow pill", () => {
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        disconnect() {}
      },
    );

    render(<AutoScrollHarness />);
    const scrollEl = screen.getByTestId("scroll-root");
    let scrollTop = 800;
    Object.defineProperties(scrollEl, {
      scrollHeight: { value: 1200, configurable: true },
      clientHeight: { value: 400, configurable: true },
      scrollTop: {
        get: () => scrollTop,
        set: (v: number) => {
          scrollTop = v;
        },
        configurable: true,
      },
    });

    // Trigger wheel-up to release auto-follow, then scroll only 120px away from bottom.
    act(() => {
      fireEvent.wheel(scrollEl, { deltaY: -40 });
      scrollTop = 680; // remaining = 120 <= 160
      fireEvent.scroll(scrollEl);
    });
    expect(screen.getByTestId("scrolled-away-flag").textContent).toBe("no");

    // Scroll 200px away from bottom -> crosses the 160px threshold.
    act(() => {
      scrollTop = 600; // remaining = 200 > 160
      fireEvent.scroll(scrollEl);
    });
    expect(screen.getByTestId("scrolled-away-flag").textContent).toBe("yes");
  });

  it("P1-C: VisualizationViewer places Open in new tab in a non-overlay top bar and respects hideOpenInNewTab", () => {
    const htmlResult = makeHtmlVisualResult("Lagrange MVT");

    const { rerender } = render(<VisualizationViewer result={htmlResult} />);
    const bar = screen.getByTestId("viz-html-header-bar");
    expect(bar.className).not.toContain("absolute");
    expect(screen.getByRole("button", { name: /Open in new tab/i })).toBeTruthy();

    rerender(<VisualizationViewer result={htmlResult} hideOpenInNewTab />);
    expect(screen.queryByTestId("viz-html-header-bar")).toBeNull();
  });

  it("P1-C: InlineVisualCard exposes Open in new tab in the outer card header", () => {
    render(
      <InlineVisualCard
        segmentKey="seg-1"
        data={{
          result: makeHtmlVisualResult("Lagrange Interactive"),
          title: "Lagrange Interactive",
          visualizer: "html",
          description: "",
          loadingMessages: [],
          streaming: false,
        }}
      />,
    );
    expect(screen.getByTestId("inline-visual-open-tab-btn")).toBeTruthy();
    expect(screen.getByTestId("inline-visual-pin-btn")).toBeTruthy();
  });

  it("P1-D: setSubjectFocusScope immediately syncs subscribed consumers across subject transitions", () => {
    const { result } = renderHook(() => useSubjectFocusScope({ workspaceId: "ws1" }));
    expect(result.current.subjectId).toBe(SUBJECT_FOCUS_ALL);

    act(() => {
      setSubjectFocusScope("h_chem", { workspaceId: "ws1" });
    });
    expect(result.current.subjectId).toBe("h_chem");

    act(() => {
      setSubjectFocusScope("u_calc", { workspaceId: "ws1" });
    });
    expect(result.current.subjectId).toBe("u_calc");

    act(() => {
      setSubjectFocusScope("u_prob", { workspaceId: "ws1" });
    });
    expect(result.current.subjectId).toBe("u_prob");
  });

  it("P1-E: ReviewScopeTree desktop rail wraps the tree in a sticky container", () => {
    render(
      <ReviewScopeTree
        overview={null}
        loading={false}
        scope={EMPTY_REVIEW_SCOPE}
        mobileOpen={false}
        onSelectOverview={() => {}}
        onSelectSubject={() => {}}
        onSelectModule={() => {}}
        onSelectUncategorized={() => {}}
      />,
    );
    const stickyWrap = screen.getByTestId("review-scope-tree-sticky");
    const navigation = stickyWrap.querySelector("nav");
    expect(navigation).toHaveAccessibleName();
    expect(navigation?.closest("aside")).toBeNull();
    expect(stickyWrap.className).toContain("md:sticky");
    expect(stickyWrap.className).toContain("md:overflow-y-auto");
  });

  it.each([
    ["disk_or_permission", "privateUpdates.diskOrPermission"],
    ["integrity_failed", "privateUpdates.integrityFailed"],
  ] as const)(
    "Updater UI: AboutSettingsPage maps %s to %s instead of generic stageFailed",
    async (errorCode, expectedKey) => {
      const caps: DesktopUpdateCapabilities = {
        mode: "bundled",
        platform: "win32",
        arch: "x64",
        coreVersion: "1.2.5",
        shellVersion: "1.2.5",
        runtimeHotSwitch: true,
        silentInstaller: true,
        canDiscardUpdate: true,
      };
      vi.stubGlobal("deeptutorDesktop", {
        updateCapabilities: async () => caps,
      });
      const failedState: DesktopUpdateState = {
        status: "failed",
        strategy: "runtime",
        version: "1.2.6",
        runtime_id: "core-1.2.6",
        operation_id: "op-1",
        manifest_sha256: "a".repeat(64),
        manifest_path: "m.json",
        installer_path: "core.tar.gz",
        installer_name: "core.tar.gz",
        downloaded_bytes: 100,
        total_bytes: 100,
        percent: 100,
        error: errorCode,
        updated_at: "",
      };
      const status: AppUpdateStatus = {
        current_version: "1.2.5",
        check_enabled: true,
        checked_at: "",
        check_error: "",
        cached: false,
        installation: {
          mode: "unknown",
          automatic_update: false,
          command: "",
          reason: "",
        },
        repository: {
          repository: "Lucern",
          url: "",
          branch: "main",
          current_revision: "a",
          latest_revision: "b",
          comparison: "behind",
          dirty: false,
          compare_url: "",
          checked: true,
        },
        is_admin: true,
        launcher_managed: false,
        job: null,
        update_available: true,
        release: {
          version: "1.2.6",
          candidate_key: "b".repeat(64),
          checksums_url: "sums",
          installer_url: "setup",
          name: "v1.2.6",
          url: "",
          published_at: "",
          excerpt: "",
          migration_warning: false,
        },
        desktop_installer_supported: true,
        desktop_runtime_supported: true,
        desktop_release_status: "installable",
        desktop_update: failedState,
      };
      mockApiFetch.mockResolvedValueOnce(Response.json(status));

      render(<AboutSettingsPage />);
      expect(await screen.findByText(expectedKey)).toBeTruthy();
      expect(screen.queryByText("privateUpdates.stageFailed")).toBeNull();
    },
  );
});
