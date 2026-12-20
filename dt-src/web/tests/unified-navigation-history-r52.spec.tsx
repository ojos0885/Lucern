import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import {
  getNavigationTargets,
  goBackInApp,
  goForwardInApp,
  getNavigationHistorySnapshot,
  markNextNavigationReplace,
  markPopstateEvent,
  recordNavigation,
  resetNavigationHistoryForTest,
  resolveFallbackBackHref,
} from "@/lib/navigation-history";
import {
  matchesShortcut,
  navBackShortcut,
  navForwardShortcut,
  shortcutKeys,
} from "@/lib/shortcuts";
import SettingsReturnTracker, { SETTINGS_RETURN_KEY } from "@/components/settings/SettingsReturnTracker";
import { NavigationHistoryButtons } from "@/components/layout/NavigationHistoryButtons";
import NavigationHistoryTracker from "@/components/layout/NavigationHistoryTracker";
import SettingsMain from "@/components/settings/SettingsMain";
import { CommandPalette } from "@/components/sidebar/CommandPalette";
import { buildStudioActions } from "@/lib/studio-commands";
import { registerPaletteContextActions } from "@/lib/studio-chrome";

const mocks = vi.hoisted(() => ({
  pathname: "/chat",
  search: "",
  push: vi.fn(),
  applyCatalogWithResult: vi.fn(),
  setActiveSection: vi.fn(),
  hasUnsavedChanges: false,
}));

vi.mock("next/navigation", () => ({
  usePathname: () => mocks.pathname,
  useSearchParams: () => new URLSearchParams(mocks.search),
  useRouter: () => ({ push: mocks.push, replace: vi.fn() }),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: { defaultValue?: string; target?: string }) => {
      if (opts?.target) return `${key}:${opts.target}`;
      return opts?.defaultValue ?? key;
    },
    i18n: { language: "en" },
  }),
}));

vi.mock("@/features/settings/store/SettingsStore", () => ({
  useSettings: () => ({
    hasUnsavedChanges: mocks.hasUnsavedChanges,
    applyCatalogWithResult: mocks.applyCatalogWithResult,
    saving: false,
    applying: false,
    toast: "Save failed",
    setActiveSection: mocks.setActiveSection,
  }),
}));

vi.mock("@/features/settings/navigation/SettingsAccessProvider", () => ({
  useSettingsAccess: () => ({ isAdmin: true, learningPolicy: null }),
}));

vi.mock("@/components/settings/SettingsNav", () => ({ default: () => null }));
vi.mock("@/components/settings/SettingsToolbar", () => ({ SettingsToolbar: () => null }));
vi.mock("@/components/settings/SettingsLoadStatusBanner", () => ({
  SettingsLoadStatusBanner: () => null,
}));
vi.mock("@/components/common/Modal", () => ({
  default: ({
    isOpen,
    children,
  }: {
    isOpen: boolean;
    children: React.ReactNode;
  }) => (isOpen ? <div role="dialog" aria-modal="true">{children}</div> : null),
}));
vi.mock("@/components/layout/LocationCrumbs", () => ({
  FeatureCrumb: () => null,
  InstanceCrumb: ({ label }: { label: React.ReactNode }) => <span>{label}</span>,
  useShelfFeature: () => null,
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
  useLearningIndex: () => ({
    sources: {
      mastery: [],
      books: [],
      reading: [],
      watching: [],
      sessions: [],
      loaded: true,
    },
  }),
}));
vi.mock("@/lib/workspaces-api", () => ({
  listWorkspaces: vi.fn().mockResolvedValue([]),
}));

const priorScroll = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollTo");
beforeAll(() => {
  Object.defineProperty(HTMLElement.prototype, "scrollTo", {
    configurable: true,
    value: vi.fn(),
  });
});

afterAll(() => {
  if (priorScroll) Object.defineProperty(HTMLElement.prototype, "scrollTo", priorScroll);
  else Reflect.deleteProperty(HTMLElement.prototype, "scrollTo");
});

beforeEach(() => {
  resetNavigationHistoryForTest();
  sessionStorage.clear();
  localStorage.clear();
  mocks.pathname = "/chat";
  mocks.search = "";
  mocks.hasUnsavedChanges = false;
  mocks.push.mockReset();
  mocks.applyCatalogWithResult.mockReset();
  mocks.setActiveSection.mockReset();
  delete (window as Window & { deeptutorDesktop?: unknown }).deeptutorDesktop;
});

afterEach(() => {
  cleanup();
  resetNavigationHistoryForTest();
  delete (window as Window & { deeptutorDesktop?: unknown }).deeptutorDesktop;
});

describe("unified navigation shortcuts and history engine (r52 + overhaul)", () => {
  it("formats and matches platform back/forward shortcuts accurately", () => {
    expect(shortcutKeys(navBackShortcut(false), false)).toEqual(["Alt", "←"]);
    expect(shortcutKeys(navForwardShortcut(false), false)).toEqual(["Alt", "→"]);
    expect(shortcutKeys(navBackShortcut(true), true)).toEqual(["⌘", "["]);
    expect(shortcutKeys(navForwardShortcut(true), true)).toEqual(["⌘", "]"]);

    const winBack = new KeyboardEvent("keydown", {
      code: "ArrowLeft",
      altKey: true,
    });
    const macBack = new KeyboardEvent("keydown", {
      code: "BracketLeft",
      metaKey: true,
    });
    expect(matchesShortcut(winBack, navBackShortcut(false), false)).toBe(true);
    expect(matchesShortcut(macBack, navBackShortcut(true), true)).toBe(true);
  });

  it("disables both back and forward buttons on cold start at /chat and renders symmetric icon-only buttons", () => {
    recordNavigation("/chat", "");
    render(<NavigationHistoryButtons pathname="/chat" />);

    const backBtn = screen.getByTestId("nav-history-back");
    const fwdBtn = screen.getByTestId("nav-history-forward");
    expect(backBtn).toBeDisabled();
    expect(fwdBtn).toBeDisabled();
    expect(backBtn.textContent?.trim()).toBe("");
    expect(fwdBtn.textContent?.trim()).toBe("");
  });

  it("navigates backward/forward through history with destination labels and truncates forward branch on new route", () => {
    recordNavigation("/chat", "");
    recordNavigation("/learning", "");
    recordNavigation("/learning/practice", "");
    recordNavigation("/chat/s-1", "");

    const { rerender } = render(<NavigationHistoryButtons pathname="/chat/s-1" />);
    const backBtn = screen.getByTestId("nav-history-back");
    const fwdBtn = screen.getByTestId("nav-history-forward");
    expect(backBtn).toBeEnabled();
    expect(backBtn).toHaveAttribute("aria-label", "navigation.backTo:Practice");
    expect(fwdBtn).toBeDisabled();

    fireEvent.click(backBtn);
    expect(mocks.push).toHaveBeenLastCalledWith("/learning/practice?dt_workspace=");
    act(() => recordNavigation("/learning/practice", "dt_workspace="));
    rerender(<NavigationHistoryButtons pathname="/learning/practice" />);
    expect(screen.getByTestId("nav-history-forward")).toBeEnabled();
    expect(screen.getByTestId("nav-history-forward")).toHaveAttribute(
      "aria-label",
      "navigation.forwardTo:Chat",
    );

    fireEvent.click(screen.getByTestId("nav-history-back"));
    expect(mocks.push).toHaveBeenLastCalledWith("/learning?dt_workspace=");
    act(() => recordNavigation("/learning", "dt_workspace="));
    rerender(<NavigationHistoryButtons pathname="/learning" />);

    fireEvent.click(screen.getByTestId("nav-history-forward"));
    expect(mocks.push).toHaveBeenLastCalledWith("/learning/practice?dt_workspace=");
    act(() => recordNavigation("/learning/practice", "dt_workspace="));
    rerender(<NavigationHistoryButtons pathname="/learning/practice" />);
    expect(screen.getByTestId("nav-history-forward")).toBeEnabled();

    // Visiting a new route truncates the abandoned forward branch (/chat/s-1).
    act(() => recordNavigation("/learning/gongkao", ""));
    rerender(<NavigationHistoryButtons pathname="/learning/gongkao" />);
    expect(getNavigationHistorySnapshot().entries.map((e) => e.pathname)).toEqual([
      "/chat",
      "/learning",
      "/learning/practice",
      "/learning/gongkao",
    ]);
    expect(screen.getByTestId("nav-history-forward")).toBeDisabled();
  });

  it("coalesces draft-to-session upgrades without leaving empty draft stops behind Back", () => {
    // 1. /chat -> /chat/s-new via replace intent coalesces
    recordNavigation("/learning/practice", "");
    recordNavigation("/chat", "");
    markNextNavigationReplace("/chat/s-new");
    recordNavigation("/chat/s-new", "");

    expect(getNavigationHistorySnapshot().entries.map((e) => e.pathname)).toEqual([
      "/learning/practice",
      "/chat/s-new",
    ]);

    // 2. /learning/reading/<ws> -> /learning/reading/<ws>/sessions/s-read always coalesces
    recordNavigation("/learning/reading/ws-1", "from=chat&session=s-new");
    recordNavigation("/learning/reading/ws-1/sessions/s-read", "from=chat&session=s-new&material=m-1");
    expect(getNavigationHistorySnapshot().entries.map((e) => e.pathname)).toEqual([
      "/learning/practice",
      "/chat/s-new",
      "/learning/reading/ws-1/sessions/s-read",
    ]);
    // Transient `from` is stripped and `session` does not split entries
    expect(getNavigationHistorySnapshot().entries[2].href).not.toContain("from=chat");
    expect(getNavigationHistorySnapshot().entries[2].href).toContain("material=m-1");

    // 3. /learning/mastery/<path>/sessions/new -> /sessions/s-m1 always coalesces
    recordNavigation("/learning/mastery/path-9/sessions/new", "");
    recordNavigation("/learning/mastery/path-9/sessions/s-m1", "");
    expect(getNavigationHistorySnapshot().entries.map((e) => e.pathname)).toEqual([
      "/learning/practice",
      "/chat/s-new",
      "/learning/reading/ws-1/sessions/s-read",
      "/learning/mastery/path-9/sessions/s-m1",
    ]);

    // explicitBackHref is ignored internally so Back returns linearly to /learning/reading/... instead of hijacking history
    goBackInApp(mocks.push, {
      pathname: "/learning/mastery/path-9/sessions/s-m1",
      explicitBackHref: "/chat/hijack-target",
    });
    expect(mocks.push).toHaveBeenLastCalledWith(
      "/learning/reading/ws-1/sessions/s-read?session=s-new&material=m-1&dt_workspace=",
    );
  });

  it("updates workspace canonicalization and transient modal/tab/view queries in place without polluting history", () => {
    recordNavigation("/chat", "");
    recordNavigation("/settings", "");
    recordNavigation("/learning/watching/vid-1", "");
    recordNavigation("/knowledge-bases", "create=textbook&dt_workspace=ws-a");
    recordNavigation("/knowledge-bases", "tab=files&compare=1&assign=2&dt_workspace=ws-a");
    recordNavigation("/learning", "video=1&handoff=1");
    recordNavigation("/learning", "");

    const entries = getNavigationHistorySnapshot().entries;
    expect(entries.map((e) => e.pathname)).toEqual([
      "/chat",
      "/knowledge-bases",
      "/learning",
    ]);
    expect(entries[1].href).toBe("/knowledge-bases?tab=files&dt_workspace=ws-a");
    expect(entries[2].href).toBe("/learning?dt_workspace=");
  });

  it("prevents rapid double-Back stale renders from truncating forward history", () => {
    recordNavigation("/chat", "");
    recordNavigation("/learning/lab", "");
    recordNavigation("/notebooks", "");
    recordNavigation("/learning/outcomes", "");

    // Rapid double Back from index 3 -> 2 -> 1 before intermediate render settles
    goBackInApp(mocks.push);
    goBackInApp(mocks.push);
    expect(getNavigationHistorySnapshot().index).toBe(1);

    // Late render from the bypassed /notebooks step must not truncate /learning/outcomes
    recordNavigation("/notebooks", "");
    expect(getNavigationHistorySnapshot().entries.map((e) => e.pathname)).toEqual([
      "/chat",
      "/learning/lab",
      "/notebooks",
      "/learning/outcomes",
    ]);
    expect(getNavigationHistorySnapshot().index).toBe(1);

    // Target /learning/lab settles cleanly
    recordNavigation("/learning/lab", "");
    expect(getNavigationHistorySnapshot().index).toBe(1);
    expect(goForwardInApp(mocks.push)).toBe(true);
    expect(mocks.push).toHaveBeenLastCalledWith("/notebooks?dt_workspace=");
  });

  it("supports multi-step browser popstate reconciliation via __dtNavId and key fallback", () => {
    recordNavigation("/chat", "");
    recordNavigation("/learning", "");
    recordNavigation("/learning/lab", "");
    recordNavigation("/learning/outcomes", "");
    const snap = getNavigationHistorySnapshot();
    expect(snap.index).toBe(3);

    // Multi-step jump back to /chat via __dtNavId
    markPopstateEvent(snap.entries[0].id);
    recordNavigation("/chat", "");
    expect(getNavigationHistorySnapshot().index).toBe(0);

    // Multi-step jump forward to /learning/lab via __dtNavId
    markPopstateEvent(snap.entries[2].id);
    recordNavigation("/learning/lab", "");
    expect(getNavigationHistorySnapshot().index).toBe(2);

    // Fallback without navId
    markPopstateEvent();
    recordNavigation("/learning", "");
    expect(getNavigationHistorySnapshot().index).toBe(1);
  });

  it("resolves smart parent fallback routes on cold entry, prepends parent for Forward, and never falls back to /", () => {
    expect(resolveFallbackBackHref("/learning/books/book-9")).toBe("/learning/books");
    expect(resolveFallbackBackHref("/learning/books/book-9/pages/p-1")).toBe("/learning/books/book-9");
    expect(resolveFallbackBackHref("/learning/mastery/path-2/sessions/s-8")).toBe("/learning/mastery/path-2");
    expect(resolveFallbackBackHref("/learning/reading/ws-3/sessions/s-9")).toBe("/learning/reading/folders/ws-3");
    expect(resolveFallbackBackHref("/space/questions")).toBe("/space");
    expect(resolveFallbackBackHref("/settings/models")).toBe("/chat");

    sessionStorage.setItem(SETTINGS_RETURN_KEY, "/");
    expect(resolveFallbackBackHref("/settings/models")).toBe("/chat");

    sessionStorage.setItem(SETTINGS_RETURN_KEY, "/learning/practice");
    expect(resolveFallbackBackHref("/settings/models")).toBe("/learning/practice");

    recordNavigation("/learning/books/book-9", "");
    const { rerender } = render(<NavigationHistoryButtons pathname="/learning/books/book-9" />);
    const backBtn = screen.getByTestId("nav-history-back");
    expect(backBtn).toBeEnabled();
    fireEvent.click(backBtn);
    expect(mocks.push).toHaveBeenCalledWith("/learning/books?dt_workspace=");

    // Cold-start parent was prepended so Forward works after settling on parent
    act(() => recordNavigation("/learning/books", ""));
    rerender(<NavigationHistoryButtons pathname="/learning/books" />);
    expect(screen.getByTestId("nav-history-forward")).toBeEnabled();
    expect(getNavigationTargets(getNavigationHistorySnapshot(), "/learning/books").forwardTarget?.pathname).toBe(
      "/learning/books/book-9",
    );
  });

  it("handles Alt+Arrow, IME keyCode 229 guard, Mouse 4/5 auxclick dedupe, and Electron IPC history", () => {
    const navHistoryHandlers: Array<(dir: "back" | "forward") => void> = [];
    (window as Window & { deeptutorDesktop?: unknown }).deeptutorDesktop = {
      onNavigateHistory: (cb: (dir: "back" | "forward") => void) => {
        navHistoryHandlers.push(cb);
        return () => {};
      },
    };

    const { rerender } = render(
      <div>
        <NavigationHistoryTracker />
        <input aria-label="draft input" />
      </div>,
    );

    mocks.pathname = "/learning";
    rerender(
      <div>
        <NavigationHistoryTracker />
        <input aria-label="draft input" />
      </div>,
    );
    expect(getNavigationHistorySnapshot().entries.map((e) => e.pathname)).toEqual([
      "/chat",
      "/learning",
    ]);

    // Ignored when target is an editable field or CJK IME composition is active (keyCode 229)
    const input = screen.getByLabelText("draft input");
    fireEvent.keyDown(input, { code: "ArrowLeft", altKey: true });
    fireEvent.keyDown(window, { code: "ArrowLeft", altKey: true, keyCode: 229 });
    expect(mocks.push).not.toHaveBeenCalled();

    // Works on document body
    act(() => {
      fireEvent.keyDown(window, { code: "ArrowLeft", altKey: true });
    });
    expect(mocks.push).toHaveBeenCalledWith("/chat?dt_workspace=");

    // Forward shortcut works when forward history exists
    act(() => {
      fireEvent.keyDown(window, { code: "ArrowRight", altKey: true });
    });
    expect(mocks.push).toHaveBeenCalledWith("/learning?dt_workspace=");

    // Mouse button 3 (Back) calls preventDefault and deduplicates mouseup+auxclick
    mocks.push.mockReset();
    const backMouseEvent = new MouseEvent("mouseup", {
      button: 3,
      cancelable: true,
      bubbles: true,
    });
    const backAuxEvent = new MouseEvent("auxclick", {
      button: 3,
      cancelable: true,
      bubbles: true,
    });
    let backNotCancelled = true;
    act(() => {
      backNotCancelled = window.dispatchEvent(backMouseEvent);
      window.dispatchEvent(backAuxEvent);
    });
    expect(backNotCancelled).toBe(false);
    expect(mocks.push).toHaveBeenCalledTimes(1);
    expect(mocks.push).toHaveBeenCalledWith("/chat?dt_workspace=");

    // Electron main process app-command IPC drives forward/back
    mocks.push.mockReset();
    act(() => {
      navHistoryHandlers.forEach((h) => h("forward"));
    });
    expect(mocks.push).toHaveBeenCalledWith("/learning?dt_workspace=");

    // Open modal blocks navigation even though mouseup default is still prevented
    mocks.push.mockReset();
    const modal = document.createElement("div");
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    document.body.appendChild(modal);

    const blockedMouseEvent = new MouseEvent("mouseup", {
      button: 3,
      cancelable: true,
      bubbles: true,
    });
    let blockedNotCancelled = true;
    act(() => {
      blockedNotCancelled = window.dispatchEvent(blockedMouseEvent);
      navHistoryHandlers.forEach((h) => h("back"));
    });
    expect(blockedNotCancelled).toBe(false);
    expect(mocks.push).not.toHaveBeenCalled();
    modal.remove();
  });

  it("preserves search query params in SettingsReturnTracker across query updates", () => {
    mocks.pathname = "/learning/reading/ws-1/sessions/s-1";
    mocks.search = "material=mat-7&dt_workspace=ws-1";
    render(<SettingsReturnTracker />);
    expect(sessionStorage.getItem(SETTINGS_RETURN_KEY)).toBe(
      "/learning/reading/ws-1/sessions/s-1?material=mat-7",
    );
  });

  it("intercepts unified header back when Settings has unsaved changes and proceeds after applying changes", async () => {
    mocks.pathname = "/settings/appearance";
    mocks.hasUnsavedChanges = true;
    mocks.applyCatalogWithResult.mockResolvedValue(true);

    recordNavigation("/learning/gongkao", "");
    recordNavigation("/settings/appearance", "");

    render(
      <SettingsMain>
        <p>Appearance</p>
      </SettingsMain>,
    );

    const headerBack = screen.getByTestId("nav-history-back");
    fireEvent.click(headerBack);

    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(mocks.push).not.toHaveBeenCalled();
    expect(getNavigationHistorySnapshot().index).toBe(1);

    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(getNavigationHistorySnapshot().index).toBe(1);

    fireEvent.click(headerBack);
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Apply and return" }));
    });
    expect(mocks.applyCatalogWithResult).toHaveBeenCalledTimes(1);
    expect(mocks.push).toHaveBeenCalledWith("/learning/gongkao?dt_workspace=");
    expect(getNavigationHistorySnapshot().index).toBe(0);

    expect(goBackInApp(mocks.push, { pathname: "/chat" })).toBe(false);
  });

  it("exposes Formula Lab in studio commands and CommandPalette search for 公式实验室 & 可视化", () => {
    const navigate = vi.fn();
    const actions = buildStudioActions({
      t: ((k: string, opts?: { defaultValue?: string }) => opts?.defaultValue ?? k) as never,
      navigate,
    });
    const labAction = actions.find((a) => a.id === "studio-open-lab");
    expect(labAction).toBeDefined();
    labAction?.run();
    expect(navigate).toHaveBeenCalledWith("/learning/lab?dt_workspace=");

    render(
      <CommandPalette
        open
        onClose={vi.fn()}
        allowedSurfaces={null}
        sessions={[]}
        onNewChat={vi.fn()}
      />,
    );

    const searchInput = screen.getByRole("combobox");
    fireEvent.change(searchInput, { target: { value: "公式实验室" } });
    expect(screen.getByText("Open Formula & Interactive Lab")).toBeInTheDocument();
    expect(screen.getAllByText("studio.learningLab").length).toBeGreaterThanOrEqual(2);

    fireEvent.change(searchInput, { target: { value: "可视化" } });
    expect(screen.getByText("Open Formula & Interactive Lab")).toBeInTheDocument();
    expect(screen.getAllByText("studio.learningLab").length).toBeGreaterThanOrEqual(2);

    // Do not navigate to the removed Co-Writer route. Outputs remain available.
    fireEvent.change(searchInput, { target: { value: "Co-Writer" } });
    expect(screen.queryByText("Co-Writer")).not.toBeInTheDocument();
    fireEvent.change(searchInput, { target: { value: "outputs.title" } });
    expect(screen.getByText("outputs.title")).toBeInTheDocument();
  });

  it("prunes gimmicky ambient/sound & legacy chat actions from CommandPalette and surfaces 9-subject STEM", () => {
    const actions = buildStudioActions({
      t: ((k: string, opts?: { defaultValue?: string }) => opts?.defaultValue ?? k) as never,
      navigate: vi.fn(),
    });
    const actionIds = actions.map((a) => a.id);
    expect(actionIds).not.toContain("studio-toggle-focus-ritual");
    expect(actionIds).not.toContain("studio-toggle-sfx");
    expect(actionIds).not.toContain("studio-open-sound-settings");
    expect(actionIds).toContain("studio-open-stem-atlas");

    const unregister = registerPaletteContextActions([
      { id: "action-markdown-note", label: "Legacy Note", detail: "Chat", run: vi.fn() },
      { id: "action-viewer", label: "Legacy Activity", detail: "Chat", run: vi.fn() },
      { id: "action-customize", label: "Legacy Customize", detail: "Chat", run: vi.fn() },
      { id: "action-save-chat", label: "Save to Notebook", detail: "Chat", run: vi.fn() },
    ]);

    try {
      render(
        <CommandPalette
          open
          onClose={vi.fn()}
          allowedSurfaces={null}
          sessions={[]}
          onNewChat={vi.fn()}
        />,
      );

      expect(screen.queryByText("Legacy Note")).toBeNull();
      expect(screen.queryByText("Legacy Activity")).toBeNull();
      expect(screen.queryByText("Legacy Customize")).toBeNull();
      expect(screen.queryByText(/Pocket/)).toBeNull();
      expect(screen.getByText("Save to Notebook")).toBeInTheDocument();

      const searchInput = screen.getByRole("combobox");
      fireEvent.change(searchInput, { target: { value: "pocket" } });
      expect(screen.queryByText(/Pocket/)).toBeNull();
      fireEvent.change(searchInput, { target: { value: "University Calculus" } });
      expect(screen.getByText("University Calculus")).toBeInTheDocument();
    } finally {
      cleanup();
      act(() => {
        unregister();
      });
    }
  });
});
