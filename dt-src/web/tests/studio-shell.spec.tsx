import fs from "node:fs";
import path from "node:path";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLabsExtensionsEnabled } from "@/lib/study-style";
import { publishStudioTaskStatus, resetStudioChromeForTest } from "@/lib/studio-chrome";
import { StudioWorkspaceHeader } from "@/components/layout/StudioWorkspaceHeader";
import { ClassicSidebarShell } from "@/features/ui-layout/classic/ClassicSidebarShell";
import { PageChromeProvider } from "@/components/layout/PageChrome";
import ContextFeatureGuide from "@/components/help/ContextFeatureGuide";
import PartnerAvatar from "@/components/partners/PartnerAvatar";

const nav = vi.hoisted(() => ({
  pathname: "/learning/practice",
  push: vi.fn(),
  collapsed: false,
  setCollapsed: vi.fn(),
  theme: "snow",
}));

vi.mock("next/navigation", () => ({
  usePathname: () => nav.pathname,
  useRouter: () => ({ push: nav.push }),
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, options?: { defaultValue?: string }) =>
      key.startsWith("b2b.nav.") ? options?.defaultValue ?? key : key,
    i18n: { language: "en" },
  }),
}));

vi.mock("@/context/AppShellContext", () => ({
  useOptionalAppShellPrefs: () => ({ fullscreenOnboarding: false }),
  useAppShell: () => ({
    theme: nav.theme,
    setTheme: vi.fn(),
    sidebarCollapsed: nav.collapsed,
    setSidebarCollapsed: nav.setCollapsed,
    zenPracticeMode: false,
    setZenPracticeMode: vi.fn(),
  }),
}));

vi.mock("@/hooks/useDevice", () => ({
  useDevice: () => ({ isMobile: false }),
}));

vi.mock("@/hooks/useAuthStatus", () => ({
  useAuthStatus: () => ({ learningPolicy: null }),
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
  useWorkspaceChoices: () => ({
    active: "",
    currentName: "General workspace",
    choices: [{ workspace_id: "", display_name: "General workspace" }],
    choose: vi.fn(),
  }),
}));

vi.mock("@/components/layout/AppShell", () => ({
  useSidebarDrawer: () => null,
}));

vi.mock("@/components/sidebar/VersionBadge", () => ({
  VersionBadge: () => <span data-testid="version-dot" />,
}));

vi.mock("@/components/sidebar/CategoryNavigation", () => ({
  CATEGORIES: [],
}));

beforeEach(() => {
  resetStudioChromeForTest();
  localStorage.clear();
  nav.pathname = "/learning/practice";
  nav.collapsed = false;
  nav.push.mockReset();
  nav.setCollapsed.mockReset();
});

afterEach(() => {
  cleanup();
  resetStudioChromeForTest();
});

it("renders 1-click primary left rail workspaces and exposes Labs & Extensions in Layer 2 when enabled", () => {
  const { rerender } = render(<ClassicSidebarShell showSessions={false} />);

  // Layer 1 primary left rail exposes strictly the 6 unified workspaces in 1 click
  const railNav = within(screen.getByRole("navigation", { name: "navigation.categories" }));
  expect(railNav.getAllByRole("link")).toHaveLength(6);
  expect(railNav.getByRole("link", { name: "Home" })).toHaveAttribute("href", "/chat");
  expect(railNav.getByTestId("sidebar-rail-mastery-link")).toHaveAccessibleName("Courses · Mastery Path");
  expect(railNav.getByTestId("sidebar-rail-mastery-link")).toHaveAttribute(
    "href",
    "/learning/mastery",
  );
  expect(railNav.getByRole("link", { name: "Review · Practice" })).toHaveAttribute(
    "href",
    "/learning/practice",
  );
  expect(railNav.getByRole("link", { name: "Library · Immersive Reading" })).toHaveAttribute(
    "href",
    "/learning/reading/materials",
  );
  expect(railNav.getByRole("link", { name: "studio.learningLab" })).toHaveAttribute(
    "href",
    "/learning/lab",
  );
  expect(railNav.getByRole("link", { name: "Notes · Notebooks" })).toHaveAttribute(
    "href",
    "/notebooks",
  );

  // Bottom utility cluster exposes Search (⌘K), Settings, Help, Account
  expect(screen.getByRole("button", { name: "navigation.search" })).toBeInTheDocument();
  expect(screen.queryByTestId("sidebar-rail-pocket-link")).toBeNull();
  expect(screen.queryByTestId("sidebar-rail-resources-link")).toBeNull();
  expect(screen.getByRole("link", { name: "Settings" })).toHaveAttribute("href", "/settings");
  expect(screen.getByRole("link", { name: "Help · How to use" })).toHaveAttribute("href", "/help");

  // Layer 2 on /learning/practice exposes Practice & Mastery Path without Labs toggle
  const subnav = screen.getByRole("navigation", { name: "studio.domain.practice" });
  expect(subnav).toHaveTextContent("Practice");
  expect(subnav).toHaveTextContent("Mastery Path");
  expect(subnav).not.toHaveTextContent("studio.cockpit");
  expect(screen.queryByRole("link", { name: "Civil service exam practice" })).toBeNull();

  // Clicking Notebooks in the primary rail switches Layer 2 to Knowledge
  fireEvent.click(railNav.getByRole("link", { name: "Notes · Notebooks" }));
  const knowledgeSubnav = screen.getByRole("navigation", { name: "studio.domain.knowledge" });
  expect(knowledgeSubnav).toHaveTextContent("Notebooks");
  expect(screen.queryByRole("link", { name: "studio.extensionsSpace" })).toBeNull();

  // Enabling Labs & Extensions exposes Learning Lab and Space inside Layer 2 (Co-Writer stays archived)
  act(() => {
    setLabsExtensionsEnabled(true);
  });
  rerender(<ClassicSidebarShell showSessions={false} />);
  expect(screen.queryByRole("link", { name: "Co-Writer" })).toBeNull();
  expect(screen.getByRole("link", { name: "studio.extensionsSpace" })).toBeInTheDocument();
});

it("renders unified 44px header with visible Exit focus pill in Zen mode and eliminates hidden learning dropdown", () => {
  const { rerender } = render(
    <PageChromeProvider>
      <StudioWorkspaceHeader />
    </PageChromeProvider>,
  );
  const header = screen.getByRole("navigation", { name: "navigation.location" });
  expect(header).toHaveClass("dt-studio-header");
  // Learning pages must NOT render a collapsed [Practice v] dropdown menu button in the header
  expect(header.querySelector('[aria-haspopup="menu"].dt-crumb')).toBeNull();

  const zenBtn = screen.getByRole("button", { name: "studio.enterZen" });
  expect(zenBtn).toHaveAttribute("aria-pressed", "false");
  fireEvent.click(zenBtn);
  expect(document.documentElement).toHaveAttribute("data-zen-mode", "true");
  const exitZenBtn = screen.getByTestId("studio-exit-zen-btn");
  expect(exitZenBtn).toHaveAttribute("aria-label", "studio.exitZen");
  expect(exitZenBtn).toHaveAttribute("aria-pressed", "true");
  expect(exitZenBtn).toHaveTextContent("studio.exitZenShort");

  // Clicking Exit focus restores normal mode
  fireEvent.click(exitZenBtn);
  expect(document.documentElement).not.toHaveAttribute("data-zen-mode");

  // Re-enter Zen and verify single-layer Esc exits Zen mode
  fireEvent.click(screen.getByRole("button", { name: "studio.enterZen" }));
  expect(document.documentElement).toHaveAttribute("data-zen-mode", "true");
  act(() => {
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
  });
  expect(document.documentElement).not.toHaveAttribute("data-zen-mode");

  // Verify studio-shell.css does not dim header controls to 0.42 opacity in Zen mode
  const shellCss = fs.readFileSync(
    path.resolve(process.cwd(), "app/studio-shell.css"),
    "utf8",
  );
  expect(shellCss).not.toMatch(/data-zen-mode="true"[^}]*opacity:\s*0\.42/);

  // Reader workspace owns its own bar -> StudioWorkspaceHeader returns null
  nav.pathname = "/learning/reading/col-1";
  rerender(
    <PageChromeProvider>
      <StudioWorkspaceHeader />
    </PageChromeProvider>,
  );
  expect(screen.queryByRole("navigation", { name: "navigation.location" })).toBeNull();
});

it("anchors account popover upward-right and docks ContextFeatureGuide into header", () => {
  render(
    <PageChromeProvider>
      <StudioWorkspaceHeader />
      <ContextFeatureGuide path="/learning/practice" />
      <ClassicSidebarShell showSessions={false} />
    </PageChromeProvider>,
  );

  fireEvent.click(screen.getByRole("button", { name: "Account" }));
  const accountMenu = screen.getByRole("menu", { name: "Account" });
  expect(accountMenu.closest(".dt-studio-rail")).toBeNull();
  expect(accountMenu.className).toContain("fixed");
  const firstMenuItem = accountMenu.querySelector('[role="menuitem"]');
  expect(firstMenuItem?.getAttribute("href")).toBe("/profile");

  const header = screen.getByRole("navigation", { name: "navigation.location" });
  const guide = header.querySelector("[data-context-guide]");
  expect(guide).not.toBeNull();
});

it("preserves full workspace session route in the header running task pill", () => {
  render(
    <PageChromeProvider>
      <StudioWorkspaceHeader />
    </PageChromeProvider>,
  );

  act(() => {
    publishStudioTaskStatus({
      activeCount: 1,
      primaryLabel: "Linear Algebra Video",
      activeSessionId: "s-read",
      activeHref: "/learning/reading/col-9/sessions/s-read?material=vid-1",
    });
  });

  expect(screen.getByRole("status")).toHaveAttribute(
    "href",
    "/learning/reading/col-9/sessions/s-read?material=vid-1",
  );
});

it("uses the local running label while the backend is generating a session title", () => {
  render(
    <PageChromeProvider>
      <StudioWorkspaceHeader />
      <ClassicSidebarShell
        showSessions
        sessions={[{ session_id: "untitled", title: "New conversation", status: "running" } as never]}
        liveSessionIds={new Set(["untitled"])}
        onSelectSession={vi.fn()}
        onRenameSession={vi.fn()}
        onDeleteSession={vi.fn()}
      />
    </PageChromeProvider>,
  );
  act(() => {
    publishStudioTaskStatus({
      activeCount: 1,
      primaryLabel: "New conversation",
      activeSessionId: "untitled",
      activeHref: "/chat/untitled",
    });
  });
  expect(screen.getByRole("status")).toHaveTextContent("studio.tasksRunning");
  expect(screen.getByTestId("sidebar-live-tasks-row")).toHaveTextContent("studio.tasksRunning");
});

it("resolves unified 4D partner emblems in PartnerAvatar and preserves initial fallback for custom partners", () => {
  const suheView = render(<PartnerAvatar name="苏禾" emoji="🌿" size={32} />);
  expect(suheView.container.querySelector("img, svg")).not.toBeNull();
  expect(suheView.container.textContent?.trim()).toBe("");
  suheView.unmount();

  const customView = render(<PartnerAvatar name="Ada" size={32} />);
  expect(customView.container.querySelector("img, svg")).toBeNull();
  expect(customView.container.textContent).toBe("A");
});

it.each(["/learning/practice", "/learning/mastery/path-u/sessions"])(
  "fits the learning trail into the space left by the sidebar and actions at %s",
  (pathname) => {
    nav.pathname = pathname;
    render(<PageChromeProvider><StudioWorkspaceHeader /></PageChromeProvider>);
    const header = screen.getByRole("navigation", { name: "navigation.location" });
    const location = header.querySelector(".dt-studio-location");
    expect(header).toHaveAttribute("data-workspace-section", "learning");
    expect(location?.querySelector('a[href="/learning"]')).toBeInTheDocument();
    expect(location?.querySelector(".dt-location-group .is-feature")).toHaveTextContent(/\S/);
    expect(location?.querySelector(".dt-page-bar-instance")).toBeInTheDocument();
    expect(location?.querySelector("button.is-feature")).toBeNull();
    const shell = fs.readFileSync(path.resolve(process.cwd(), "app/studio-shell.css"), "utf8");
    expect(shell).toMatch(/\.dt-studio-location\s*\{[^}]*container:\s*studio-location \/ inline-size/);
    expect(shell).toMatch(/\.dt-location-group\s*\{[^}]*white-space:\s*nowrap/);
    expect(shell).toContain("@container studio-location");
  },
);

it("keeps top-bar CSS safe against horizontal overlap and verifies partner route is stripped", () => {
  const css = fs.readFileSync(
    path.resolve(process.cwd(), "app/workspace-surfaces.css"),
    "utf8",
  );
  expect(css).toMatch(/\.dt-crumb\s*\{[^}]*min-width:\s*0;[^}]*overflow:\s*hidden;/);
  expect(css).toMatch(/\.dt-bar-tabs\s*\{[^}]*min-width:\s*0;[^}]*flex-shrink:\s*1;[^}]*overflow-x:\s*auto;/);
  expect(css).toMatch(/\.dt-page-bar-actions\s*\{[^}]*flex-wrap:\s*nowrap;/);

  expect(
    fs.existsSync(path.resolve(process.cwd(), "app/(workspace)/partners/[partnerId]/page.tsx")),
  ).toBe(false);
});

it("toggles data-scrolled on .dt-studio-header and renders single-line liveSessionIds status in ClassicSidebarShell", () => {
  const onSelectSession = vi.fn();
  const { container } = render(
    <div className="dt-app-main">
      <PageChromeProvider>
        <StudioWorkspaceHeader />
      </PageChromeProvider>
      <div data-testid="studio-scroller" style={{ overflowY: "auto", height: 200 }}>
        <div style={{ height: 800 }} />
      </div>
      <ClassicSidebarShell
        showSessions
        sessions={[
          {
            session_id: "sess-live-1",
            title: "Wave 1 Paper Review",
            created_at: 1000,
            updated_at: 2000,
            status: "running",
          } as never,
        ]}
        liveSessionIds={new Set(["sess-live-1"])}
        onSelectSession={onSelectSession}
        onRenameSession={vi.fn()}
        onDeleteSession={vi.fn()}
      />
    </div>,
  );

  const header = container.querySelector(".dt-studio-header");
  expect(header).not.toBeNull();
  expect(header).not.toHaveAttribute("data-scrolled");

  const scroller = screen.getByTestId("studio-scroller");
  Object.defineProperty(scroller, "scrollTop", { value: 32, configurable: true });
  act(() => {
    fireEvent.scroll(scroller);
  });
  expect(header).toHaveAttribute("data-scrolled", "true");

  const liveRow = screen.getByTestId("sidebar-live-tasks-row");
  expect(liveRow).toHaveTextContent("Wave 1 Paper Review");
  fireEvent.click(liveRow);
  expect(onSelectSession).toHaveBeenCalledWith(
    "sess-live-1",
    expect.objectContaining({ session_id: "sess-live-1" }),
  );
});
