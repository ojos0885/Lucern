import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const hoisted = vi.hoisted(() => ({
  pathname: "/learning/mastery",
  push: vi.fn(),
  prefetch: vi.fn(),
  apiFetch: vi.fn(),
  workspaceChoices: {
    active: "",
    currentName: "General workspace",
    choices: [{ workspace_id: "", display_name: "General workspace" }] as Array<{
      workspace_id: string;
      display_name: string;
    }>,
    choose: vi.fn(),
  },
  learningSources: {
    books: [],
    mastery: [],
    reading: [],
    watching: [],
    practice: [],
  } as Record<string, unknown>,
}));

vi.mock("next/navigation", () => ({
  usePathname: () => hoisted.pathname,
  useRouter: () => ({ push: hoisted.push, prefetch: hoisted.prefetch }),
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: { defaultValue?: string }) => opts?.defaultValue ?? key,
    i18n: { language: "en" },
  }),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => hoisted.apiFetch(...args),
  apiUrl: (path: string) => path,
}));

vi.mock("@/lib/auth", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/auth")>();
  return {
    ...actual,
    fetchAuthStatus: vi.fn(async () => null),
  };
});

vi.mock("@/hooks/useAuthStatus", () => ({
  useAuthStatus: () => ({ learningPolicy: null, enabled: false }),
}));

vi.mock("@/hooks/useDevice", () => ({
  useDevice: () => ({ isMobile: false }),
}));

vi.mock("@/hooks/useModules", () => ({
  useModules: () => ({ available: () => true }),
}));

vi.mock("@/features/capabilities/useCapabilityCatalog", () => ({
  useCapabilityFilter: () => null,
}));

vi.mock("@/components/access/CapabilityAccessContext", () => ({
  useCapabilityAccess: () => ({ has: () => true }),
}));

vi.mock("@/hooks/useChatWorkspaces", () => ({
  useChatWorkspaces: () => ({ workspaces: [], error: "" }),
}));

vi.mock("@/components/workspaces/useWorkspaceChoices", () => ({
  useWorkspaceChoices: () => hoisted.workspaceChoices,
}));

vi.mock("@/hooks/useLearningIndex", () => ({
  useLearningIndex: () => ({
    sources: hoisted.learningSources,
  }),
}));

vi.mock("@/components/layout/AppShell", () => ({
  useSidebarDrawer: () => null,
}));

vi.mock("@/components/sidebar/VersionBadge", () => ({
  VersionBadge: () => <span data-testid="version-dot" />,
}));

import * as clientCacheModule from "@/lib/client-cache";
import {
  clearClientCache,
  getClientCacheSize,
  MAX_CLIENT_CACHE_ENTRIES,
  readClientCache,
  withClientCache,
} from "@/lib/client-cache";
import {
  invalidateLearningLibraryCache,
  learningLibrary,
  readCachedLearningLibrary,
} from "@/lib/learning-library";
import {
  AppShellProvider,
  useAppShell,
  useAppShellPrefs,
  useAppShellSession,
} from "@/context/AppShellContext";
import { WorkspacePill } from "@/components/workspaces/WorkspacePill";
import { WorkspaceMenu } from "@/components/sidebar/WorkspaceMenu";
import { CommandPalette } from "@/components/sidebar/CommandPalette";
import { StudioWorkspaceHeader } from "@/components/layout/StudioWorkspaceHeader";
import { ClassicSidebarShell } from "@/features/ui-layout/classic/ClassicSidebarShell";
import { PageChromeProvider } from "@/components/layout/PageChrome";
import { WorkspaceRuntimeBoundary } from "@/components/workspaces/WorkspaceRuntimeBoundary";
import { useSubjectFocusScope } from "@/hooks/useSubjectFocusScope";
import { rememberWorkspaceId } from "@/lib/workspace-scope";

Element.prototype.scrollIntoView = vi.fn();

beforeEach(() => {
  clearClientCache();
  localStorage.clear();
  localStorage.setItem("deeptutor-language", "en");
  localStorage.setItem("deeptutor-response-language", "en");
  localStorage.setItem("deeptutor-theme", "light");
  sessionStorage.clear();
  rememberWorkspaceId("");
  window.history.replaceState(null, "", "/learning/mastery");
  hoisted.pathname = "/learning/mastery";
  hoisted.push.mockReset();
  hoisted.prefetch.mockReset();
  hoisted.apiFetch.mockReset();
  hoisted.apiFetch.mockResolvedValue({
    ok: true,
    json: async () => ({ items: [], unavailable_workspaces: [], can_create: true }),
  } as Response);
  hoisted.workspaceChoices = {
    active: "",
    currentName: "General workspace",
    choices: [{ workspace_id: "", display_name: "General workspace" }],
    choose: vi.fn(),
  };
  hoisted.learningSources = {
    books: [],
    mastery: [],
    reading: [],
    watching: [],
    practice: [],
  };
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("F2 Track A: Single-Workspace, LRU Cache, AppShell Split & Header Convergence", () => {
  it("enforces MAX_CLIENT_CACHE_ENTRIES = 256 O(1) LRU eviction on read & write", async () => {
    expect(MAX_CLIENT_CACHE_ENTRIES).toBe(256);

    for (let i = 0; i < 256; i += 1) {
      await withClientCache(`item-${i}`, async () => i, { scope: "s1" });
    }
    expect(getClientCacheSize()).toBe(256);

    // Touch item-0 so item-1 becomes the oldest LRU entry
    expect(readClientCache<number>("item-0", { scope: "s1" })).toBe(0);

    await withClientCache("item-256", async () => 256, { scope: "s1" });
    expect(getClientCacheSize()).toBe(256);
    expect(readClientCache<number>("item-0", { scope: "s1" })).toBe(0);
    expect(readClientCache<number>("item-1", { scope: "s1" })).toBeUndefined();
    expect(readClientCache<number>("item-256", { scope: "s1" })).toBe(256);
  });

  it("deduplicates workspace scope in learning-library cache keys and preserves isolation", async () => {
    const withCacheSpy = vi.spyOn(clientCacheModule, "withClientCache");
    const readCacheSpy = vi.spyOn(clientCacheModule, "readClientCache");

    window.history.replaceState(null, "", "/learning/mastery?dt_workspace=ws_alpha");
    await learningLibrary("mastery");

    expect(withCacheSpy).toHaveBeenCalledWith(
      "learning-library:mastery",
      expect.any(Function),
      expect.objectContaining({ scope: "ws_alpha" }),
    );
    // Ensure key does not embed ws_alpha when scope already supplies ws_alpha
    expect(withCacheSpy.mock.calls[0]?.[0]).not.toContain("ws_alpha");

    const cachedAlpha = readCachedLearningLibrary("mastery");
    expect(cachedAlpha).toBeDefined();
    expect(readCacheSpy).toHaveBeenCalledWith(
      "learning-library:mastery",
      expect.objectContaining({ scope: "ws_alpha", allowStale: true }),
    );

    // Workspace isolation: switching to ws_beta does not read ws_alpha's entry
    window.history.replaceState(null, "", "/learning/mastery?dt_workspace=ws_beta");
    expect(readCachedLearningLibrary("mastery")).toBeUndefined();

    // Switching back and invalidating clears only ws_alpha's mastery cache
    window.history.replaceState(null, "", "/learning/mastery?dt_workspace=ws_alpha");
    await learningLibrary("reading");
    invalidateLearningLibraryCache("mastery");
    expect(readCachedLearningLibrary("mastery")).toBeUndefined();
    expect(readCachedLearningLibrary("reading")).toBeDefined();

    // Regression: invalidating ws_1 must NOT evict prefix-colliding ws_10
    window.history.replaceState(null, "", "/learning/mastery?dt_workspace=ws_1");
    await learningLibrary("mastery");
    window.history.replaceState(null, "", "/learning/mastery?dt_workspace=ws_10");
    await learningLibrary("mastery");

    window.history.replaceState(null, "", "/learning/mastery?dt_workspace=ws_1");
    invalidateLearningLibraryCache("mastery");
    expect(readCachedLearningLibrary("mastery")).toBeUndefined();

    window.history.replaceState(null, "", "/learning/mastery?dt_workspace=ws_10");
    expect(readCachedLearningLibrary("mastery")).toBeDefined();
  });

  it("splits AppShellSessionContext and AppShellPrefsContext without rerendering prefs-only consumers", () => {
    const onPrefsRender = vi.fn();
    const onSessionRender = vi.fn();

    const PrefsProbe = React.memo(function PrefsProbe() {
      onPrefsRender();
      const prefs = useAppShellPrefs();
      return <div data-testid="prefs-theme">{prefs.theme}</div>;
    });

    function SessionProbe() {
      onSessionRender();
      const session = useAppShellSession();
      return (
        <div>
          <div data-testid="session-id">{session.activeSessionId ?? "none"}</div>
          <button
            type="button"
            data-testid="set-session-btn"
            onClick={() => session.setActiveSessionId("sess-42")}
          >
            Set session
          </button>
        </div>
      );
    }

    function CompatProbe() {
      const compat = useAppShell();
      return (
        <div
          data-testid="compat-session"
          data-has-sidebar={String(typeof compat.sidebarCollapsed === "boolean")}
        >
          {compat.activeSessionId ?? "none"}
        </div>
      );
    }

    render(
      <AppShellProvider>
        <PrefsProbe />
        <SessionProbe />
        <CompatProbe />
      </AppShellProvider>,
    );

    const initialPrefsRenders = onPrefsRender.mock.calls.length;
    const initialSessionRenders = onSessionRender.mock.calls.length;

    act(() => {
      fireEvent.click(screen.getByTestId("set-session-btn"));
    });

    expect(screen.getByTestId("session-id")).toHaveTextContent("sess-42");
    expect(screen.getByTestId("compat-session")).toHaveTextContent("sess-42");
    expect(screen.getByTestId("compat-session")).toHaveAttribute("data-has-sidebar", "true");
    expect(onSessionRender.mock.calls.length).toBeGreaterThan(initialSessionRenders);
    // PrefsProbe must NOT re-render on activeSessionId updates
    expect(onPrefsRender.mock.calls.length).toBe(initialPrefsRenders);
  });

  it("hides WorkspacePill in single-workspace mode before L99 for both readOnly=false and readOnly=true", () => {
    const { container, rerender } = render(
      <WorkspacePill workspaces={[]} workspaceId="" onSelect={vi.fn()} readOnly={false} />,
    );
    expect(container.firstChild).toBeNull();

    rerender(
      <WorkspacePill workspaces={[]} workspaceId="" onSelect={vi.fn()} readOnly={true} />,
    );
    expect(container.firstChild).toBeNull();

    const customWs = {
      workspace_id: "ws_phys",
      kind: "workspace" as const,
      follows_root: true,
      display_name: "Physics",
      path: "/materials/phys",
      archived: false,
      status: "ready" as const,
      error: "",
      created_at: "",
    };

    rerender(
      <WorkspacePill
        workspaces={[customWs]}
        workspaceId="ws_phys"
        onSelect={vi.fn()}
        readOnly={true}
      />,
    );
    expect(screen.getAllByText("Physics").length).toBeGreaterThan(0);
  });

  it("collapses multi-workspace switcher noise in WorkspaceMenu when in single-workspace mode", () => {
    const { container, rerender } = render(<WorkspaceMenu />);
    const menuRoot = container.querySelector(".dt-workspace-menu");
    expect(menuRoot).toHaveAttribute("data-single-workspace", "true");

    // Open menu: should omit redundant "Workspace" list & "General workspace" item, keeping New workspace action
    fireEvent.click(screen.getByRole("button", { name: /General workspace/i }));
    expect(screen.queryByRole("menuitem", { name: "General workspace" })).toBeNull();
    expect(screen.getByTestId("quick-create-workspace-btn")).toBeInTheDocument();

    hoisted.workspaceChoices = {
      active: "",
      currentName: "General workspace",
      choices: [
        { workspace_id: "", display_name: "General workspace" },
        { workspace_id: "ws_1", display_name: "Calculus" },
      ],
      choose: vi.fn(),
    };
    rerender(<WorkspaceMenu />);
    expect(container.querySelector(".dt-workspace-menu")).not.toHaveAttribute(
      "data-single-workspace",
    );
    expect(screen.getByRole("menuitem", { name: "Calculus" })).toBeInTheDocument();
  });

  it("syncs useSubjectFocusScope across consumers via URL -> sessionStorage without unmounting WorkspaceRuntimeBoundary", () => {
    window.history.replaceState(null, "", "/learning/mastery?subject=h_math");
    let boundaryMounts = 0;

    function BoundaryChild() {
      React.useEffect(() => {
        boundaryMounts += 1;
      }, []);
      const { subjectId, isScoped } = useSubjectFocusScope();
      return (
        <div data-testid="consumer-a" data-scoped={String(isScoped)}>
          {subjectId}
        </div>
      );
    }

    function Controls() {
      const { subjectId, setSubjectId, clearSubject } = useSubjectFocusScope();
      return (
        <div>
          <span data-testid="consumer-b">{subjectId}</span>
          <button type="button" onClick={() => setSubjectId("u_calc")}>
            Pick Calc
          </button>
          <button type="button" onClick={clearSubject}>
            Clear
          </button>
        </div>
      );
    }

    render(
      <WorkspaceRuntimeBoundary>
        <BoundaryChild />
        <Controls />
      </WorkspaceRuntimeBoundary>,
    );

    expect(screen.getByTestId("consumer-a")).toHaveTextContent("h_math");
    expect(screen.getByTestId("consumer-a")).toHaveAttribute("data-scoped", "true");
    expect(boundaryMounts).toBe(1);

    const t0 = performance.now();
    act(() => {
      fireEvent.click(screen.getByRole("button", { name: "Pick Calc" }));
    });
    const elapsedMs = performance.now() - t0;

    expect(elapsedMs).toBeLessThanOrEqual(50);
    expect(screen.getByTestId("consumer-a")).toHaveTextContent("u_calc");
    expect(screen.getByTestId("consumer-b")).toHaveTextContent("u_calc");
    expect(sessionStorage.getItem("dt_subject_focus:general")).toBe("u_calc");
    expect(boundaryMounts).toBe(1);

    act(() => {
      fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    });
    expect(screen.getByTestId("consumer-a")).toHaveTextContent("all");
    expect(screen.getByTestId("consumer-a")).toHaveAttribute("data-scoped", "false");
    expect(sessionStorage.getItem("dt_subject_focus:general")).toBeNull();
  });

  it("renders warm-paper quick filter pills in CommandPalette empty and no-results states and handles partial learning sources safely", () => {
    hoisted.learningSources = {};
    render(
      <CommandPalette
        open
        onClose={vi.fn()}
        allowedSurfaces={null}
        sessions={[]}
        onNewChat={vi.fn()}
      />,
    );

    const toolbar = screen.getByTestId("palette-quick-filters");
    expect(toolbar).toBeInTheDocument();
    // Toolbar must sit outside role="listbox" (valid ARIA structure)
    expect(toolbar.closest('[role="listbox"]')).toBeNull();
    const coursesPill = screen.getByTestId("palette-filter-courses");
    expect(coursesPill.className).toContain("min-h-[36px]");
    expect(coursesPill.className).not.toMatch(/shadow-|dark:|transition-all/);

    // Enter unmatched query -> shows noResults + quick filter pills
    const input = screen.getByRole("combobox");
    fireEvent.change(input, { target: { value: "zzzzunmatchedquery999" } });
    expect(screen.getByText("navigation.noResults")).toBeInTheDocument();
    expect(screen.getByTestId("palette-quick-filters")).toBeInTheDocument();

    // Clicking Wiki pill recovers immediately without duplicate rows
    fireEvent.click(screen.getByTestId("palette-filter-wiki"));
    expect(input).toHaveValue("");
    expect(screen.getByText("Open Knowledge Wiki")).toBeInTheDocument();
    const optionIds = Array.from(
      document.querySelectorAll('#dt-palette-results [role="option"]'),
    ).map((el) => el.textContent);
    expect(new Set(optionIds).size).toBe(optionIds.length);
  });

  it("converges StudioWorkspaceHeader into 2 layers, integrates SubjectFocusScope, and throttles scroll via cached .dt-app-main ref", () => {
    const rafQueue: FrameRequestCallback[] = [];
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => {
      rafQueue.push(cb);
      return rafQueue.length;
    });
    vi.spyOn(window, "cancelAnimationFrame").mockImplementation(() => undefined);

    const { container } = render(
      <div className="dt-app-main">
        <PageChromeProvider>
          <StudioWorkspaceHeader />
        </PageChromeProvider>
        <div data-testid="studio-scroller" style={{ overflowY: "auto", height: 200 }}>
          <div style={{ height: 800 }} />
        </div>
        <div role="dialog" data-testid="dialog-scroller" />
      </div>,
    );

    const header = container.querySelector(".dt-studio-header");
    expect(header).toHaveAttribute("data-header-layers", "2");
    expect(header?.querySelector('[data-header-layer="context"]')).not.toBeNull();
    expect(header?.querySelector('[data-header-layer="actions"]')).not.toBeNull();

    // SubjectFocusScope integrated in header
    fireEvent.click(screen.getByTestId("header-subject-focus-trigger"));
    const menu = screen.getByTestId("header-subject-focus-menu");
    expect(menu).toBeInTheDocument();
    fireEvent.click(screen.getByRole("menuitemradio", { name: "University Calculus" }));
    const subjectTrigger = screen.getByTestId("header-subject-focus-trigger");
    expect(subjectTrigger).toHaveAccessibleName("University Calculus");
    expect(subjectTrigger).toHaveTextContent(/^Calculus$/);

    // Dialog scroll is ignored
    const dialogScroller = screen.getByTestId("dialog-scroller");
    Object.defineProperty(dialogScroller, "scrollTop", { value: 40, configurable: true });
    act(() => {
      fireEvent.scroll(dialogScroller);
    });
    expect(header).not.toHaveAttribute("data-scrolled");

    // Child inside .dt-app-main toggles data-scrolled and rAF throttles rapid events
    const scroller = screen.getByTestId("studio-scroller");
    Object.defineProperty(scroller, "scrollTop", { value: 32, configurable: true });
    act(() => {
      fireEvent.scroll(scroller);
      fireEvent.scroll(scroller);
    });
    expect(header).toHaveAttribute("data-scrolled", "true");
    expect(rafQueue.length).toBe(1);

    Object.defineProperty(scroller, "scrollTop", { value: 0, configurable: true });
    act(() => {
      fireEvent.scroll(scroller);
      while (rafQueue.length) rafQueue.shift()?.(16);
    });
    expect(header).not.toHaveAttribute("data-scrolled");
  });

  it("debounces primary nav summary pre-warming on pointerEnter/focus without stampeding", async () => {
    vi.useFakeTimers();

    try {
      await act(async () => {
        render(
          <AppShellProvider>
            <ClassicSidebarShell showSessions={false} />
          </AppShellProvider>,
        );
        await vi.dynamicImportSettled();
      });

      const masteryLink = screen.getByTestId("sidebar-rail-mastery-link");
      const notebooksLink = screen.getByRole("link", { name: "Notes · Notebooks & Cheatsheets" });

      // Rapid sweep from mastery -> notebooks cancels mastery's debounced fetch
      act(() => {
        fireEvent.pointerEnter(masteryLink);
      });
      expect(hoisted.prefetch).toHaveBeenCalledWith("/learning/mastery");

      act(() => {
        vi.advanceTimersByTime(50);
        fireEvent.focus(notebooksLink);
      });
      expect(hoisted.prefetch).toHaveBeenCalledWith("/notebooks");

      // Only notebooks should warm after 120ms debounce
      await act(async () => {
        await vi.advanceTimersByTimeAsync(150);
        await vi.dynamicImportSettled();
      });

      const urls = hoisted.apiFetch.mock.calls.map((c) => String(c[0]));
      expect(urls.some((u) => u.includes("learning-library/mastery"))).toBe(false);
      expect(urls.some((u) => u.includes("/api/notebooks"))).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });
});

it("P0-02 filters in place and discards a stale explicit course lookup", async () => {
  render(<PageChromeProvider><StudioWorkspaceHeader /></PageChromeProvider>);
  const menu = () => fireEvent.click(screen.getByTestId("header-subject-focus-trigger"));
  const before = window.location.href;
  menu();
  fireEvent.click(screen.getByRole("menuitemradio", { name: "University Calculus" }));
  expect(window.location.href).toBe(before);
  expect(hoisted.apiFetch.mock.calls.map(([url]) => url).join(" ")).not.toMatch(/mastery|placement/);
  expect(hoisted.push).not.toHaveBeenCalled();
  let resolve!: (value: Response) => void;
  hoisted.apiFetch.mockImplementationOnce(() => new Promise<Response>(done => { resolve = done; }));
  menu();
  fireEvent.click(screen.getByTestId("header-subject-visit"));
  await act(async () => { await Promise.resolve(); });
  fireEvent.click(screen.getByTestId("header-subject-focus-clear"));
  await act(async () => { resolve(Response.json({ items: [] })); });
  expect(hoisted.push).not.toHaveBeenCalled();
  expect(hoisted.apiFetch.mock.calls.map(([url]) => url).join(" ")).not.toContain("placement/commit");
});

it("P0-02 visits only the matching course in the active workspace on explicit request", async () => {
  const workspace = "ws_calc";
  hoisted.workspaceChoices.active = workspace;
  window.history.replaceState(null, "", "/learning/mastery?dt_workspace=ws_calc");
  hoisted.apiFetch.mockImplementation(async () => Response.json({ items: [
    { atlas_subject_id: "u_calc", content_workspace_id: "ws_other", path_id: "other" },
    { atlas_subject_id: "u_calc", content_workspace_id: workspace, path_id: "selected" },
  ] }));
  render(<PageChromeProvider><StudioWorkspaceHeader /></PageChromeProvider>);
  const menu = () => fireEvent.click(screen.getByTestId("header-subject-focus-trigger"));
  menu();
  fireEvent.click(screen.getByRole("menuitemradio", { name: "University Calculus" }));
  expect(hoisted.push).not.toHaveBeenCalled();
  menu();
  fireEvent.click(screen.getByTestId("header-subject-visit"));
  await waitFor(() => expect(hoisted.push).toHaveBeenCalledTimes(1));
  expect(hoisted.apiFetch.mock.calls.map(([url]) => url)).toContain("/api/dashboard/learning-library/mastery");
  expect(hoisted.push).toHaveBeenCalledWith("/learning/mastery/selected?dt_workspace=ws_calc");
  expect(hoisted.apiFetch.mock.calls.map(([url]) => url).join(" ")).not.toContain("placement/commit");
});
