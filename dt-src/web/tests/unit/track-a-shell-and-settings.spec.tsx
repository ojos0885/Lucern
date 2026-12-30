import fs from "node:fs";
import path from "node:path";
import React from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const hoisted = vi.hoisted(() => ({
  pathname: "/learning/practice",
  push: vi.fn(),
  prefetch: vi.fn(),
  apiFetch: vi.fn(),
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
  apiUrl: (p: string) => p,
}));

vi.mock("@/lib/auth", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/auth")>();
  return {
    ...actual,
    fetchAuthStatus: vi.fn(async () => ({
      enabled: false,
      authenticated: true,
      user_id: "local-admin",
      username: "Default",
      role: "admin",
      learning_policy: null,
    })),
  };
});

vi.mock("@/hooks/useAuthStatus", () => ({
  useAuthStatus: () => ({
    learningPolicy: null,
    enabled: false,
    loading: false,
    statusAvailable: false,
    familyProfiles: [],
    activeFamilyProfileId: null,
    userId: "local-admin",
    guardianPinSet: false,
  }),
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

vi.mock("@/components/sidebar/StudioAccountMenu", () => ({
  StudioAccountMenu: () => <div data-testid="account-menu-stub" />,
}));

vi.mock("@/components/settings/ProvidersWorkspace", () => ({
  ProvidersWorkspace: () => <div data-testid="providers-workspace-stub" />,
}));

vi.mock("@/components/chat/home/FirstRunModelWizard", () => ({
  default: ({ onDismiss }: { onDismiss?: () => void }) => (
    <div data-testid="first-run-model-wizard">
      {onDismiss && (
        <button type="button" data-testid="wizard-close-btn" onClick={onDismiss}>
          Close
        </button>
      )}
    </div>
  ),
}));

import {
  SIDEBAR_COLLAPSED_STORAGE_KEY,
  hasStoredSidebarCollapsed,
  readStoredLanguage,
  readStoredSidebarCollapsed,
  readStoredSidebarCollapsedPreference,
  writeStoredSidebarCollapsed,
} from "@/lib/app-shell-storage";
import { AppShellProvider, useAppShell } from "@/context/AppShellContext";
import { ClassicSidebarShell } from "@/features/ui-layout/classic/ClassicSidebarShell";
import { PRIMARY_NAV } from "@/components/sidebar/nav-entries";
import { studioDomainForPath } from "@/lib/studio-domains";
import { StudioWorkspaceHeader } from "@/components/layout/StudioWorkspaceHeader";
import { PageChromeProvider } from "@/components/layout/PageChrome";
import { InstanceCrumb } from "@/components/layout/LocationCrumbs";
import Tooltip from "@/shared/ui/Tooltip";
import SettingsNav from "@/components/settings/SettingsNav";
import { SettingsAccessProvider } from "@/features/settings/navigation/SettingsAccessProvider";
import { NavigationRow } from "@/components/sidebar/NavigationPrimitives";
import { WebDavSettings } from "@/features/settings/sections/mobile-sync/WebDavSettings";
import LlmSettingsPage from "@/features/settings/sections/models/LlmSettingsSection";
import {
  SettingsProvider,
  defaultCatalog,
  useSettings,
} from "@/features/settings/store/SettingsStore";

function setViewportWidth(width: number) {
  Object.defineProperty(window, "innerWidth", {
    configurable: true,
    writable: true,
    value: width,
  });
  window.dispatchEvent(new Event("resize"));
}

describe("Track A — Shell / Sidebar / Breadcrumbs / Settings / Language Hydration", () => {
  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem("deeptutor-language", "en");
    localStorage.setItem("deeptutor-response-language", "en");
    localStorage.setItem("deeptutor-theme", "light");
    sessionStorage.clear();
    hoisted.pathname = "/learning/practice";
    hoisted.push.mockReset();
    hoisted.prefetch.mockReset();
    hoisted.apiFetch.mockReset();
    hoisted.apiFetch.mockImplementation(async (url: string) => {
      if (String(url).includes("/api/settings/ui")) {
        return new Response(
          JSON.stringify({
            language: "en",
            response_language: "en",
            theme: "light",
          }),
          { status: 200 },
        );
      }
      if (String(url).includes("/api/settings")) {
        return new Response(
          JSON.stringify({
            ui: {
              theme: "light",
              language: "en",
              response_language: "en",
            },
            catalog: defaultCatalog(),
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });
    setViewportWidth(1440);
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("distinguishes unset vs explicit sidebar collapse preference and auto-collapses on <1280px or <=2 static entries without dynamic lists", async () => {
    expect(hasStoredSidebarCollapsed()).toBe(false);
    expect(readStoredSidebarCollapsedPreference()).toBeNull();
    expect(readStoredSidebarCollapsed()).toBe(false);

    writeStoredSidebarCollapsed(false);
    expect(hasStoredSidebarCollapsed()).toBe(true);
    expect(readStoredSidebarCollapsedPreference()).toBe(false);
    expect(readStoredSidebarCollapsed()).toBe(false);

    writeStoredSidebarCollapsed(true);
    expect(hasStoredSidebarCollapsed()).toBe(true);
    expect(readStoredSidebarCollapsedPreference()).toBe(true);
    expect(readStoredSidebarCollapsed()).toBe(true);

    localStorage.clear();
    // 1. No preference + 1440px + /learning/practice (<=2 static entries, 0 sessions) -> collapsed
    setViewportWidth(1440);
    hoisted.pathname = "/learning/practice";
    let container!: HTMLElement;
    let rerender!: (ui: React.ReactElement) => void;
    await act(async () => {
      const view = render(
        <AppShellProvider>
          <ClassicSidebarShell showSessions={false} />
        </AppShellProvider>,
      );
      container = view.container;
      rerender = view.rerender;
      await vi.dynamicImportSettled();
    });
    expect(container.querySelector(".dt-studio-panel")).toBeNull();

    // 2. No preference + 1440px + /chat with sessions (dynamic list present) -> expanded
    hoisted.pathname = "/chat";
    rerender(
      <AppShellProvider>
        <ClassicSidebarShell
          showSessions
          sessions={[
            {
              session_id: "s-1",
              title: "Calculus Chat",
              created_at: 1000,
              updated_at: 2000,
            } as never,
          ]}
          onSelectSession={vi.fn()}
          onRenameSession={vi.fn()}
          onDeleteSession={vi.fn()}
        />
      </AppShellProvider>,
    );
    expect(container.querySelector(".dt-studio-panel")).not.toBeNull();

    // 3. Resize below 1280px without user preference -> collapses dynamically
    act(() => {
      setViewportWidth(1024);
    });
    expect(container.querySelector(".dt-studio-panel")).toBeNull();

    // 4. User manually expands -> persists "0" and stays expanded even at 1024px or <=2 entries
    fireEvent.click(screen.getByRole("button", { name: "Expand sidebar" }));
    expect(localStorage.getItem(SIDEBAR_COLLAPSED_STORAGE_KEY)).toBe("0");
    expect(hasStoredSidebarCollapsed()).toBe(true);
    expect(container.querySelector(".dt-studio-panel")).not.toBeNull();

    hoisted.pathname = "/learning/practice";
    rerender(
      <AppShellProvider>
        <ClassicSidebarShell showSessions={false} />
      </AppShellProvider>,
    );
    expect(container.querySelector(".dt-studio-panel")).not.toBeNull();
  });

  it("maps /learning/lab, /memory, and /knowledge-bases away from knowledge/favorites in studioDomainForPath and header", () => {
    expect(studioDomainForPath("/learning/lab")).toBe("practice");
    expect(studioDomainForPath("/memory")).toBe("reading");
    expect(studioDomainForPath("/knowledge-bases")).toBe("reading");

    for (const route of ["/learning/lab", "/memory", "/knowledge-bases"]) {
      hoisted.pathname = route;
      const { unmount } = render(
        <PageChromeProvider>
          <StudioWorkspaceHeader />
        </PageChromeProvider>,
      );
      const nav = screen.getByRole("navigation", { name: "navigation.location" });
      expect(nav).not.toHaveTextContent("笔记与写作");
      expect(nav).not.toHaveTextContent("收藏夹");
      unmount();
    }
  });

  it("renders math in instance choices on demand without changing selection", async () => {
    const choice = { id: "doc-1", label: "Energy $E=mc^2$" };
    const load = vi.fn(async () => [choice]);
    const onSelect = vi.fn();
    render(
      <InstanceCrumb
        label="Document"
        menuLabel="Documents"
        load={load}
        onSelect={onSelect}
      />,
    );
    const trigger = screen.getByRole("button", { name: "Document" });
    expect(load).not.toHaveBeenCalled();

    fireEvent.click(trigger);
    await act(async () => { await vi.dynamicImportSettled(); });
    const entry = await screen.findByRole("menuitem");
    expect(entry).toHaveTextContent("Energy");
    expect(entry.querySelector(".katex")).not.toBeNull();
    expect(load).toHaveBeenCalledTimes(1);
    fireEvent.click(entry);
    expect(onSelect).toHaveBeenCalledWith(choice);
    expect(trigger).toHaveAttribute("aria-expanded", "false");
  });

  it("enforces breadcrumb container min-w-0 flex-1 overflow-hidden and instance crumb min/max width guards", () => {
    hoisted.pathname = "/notebooks/nb-1";
    const { container } = render(
      <PageChromeProvider>
        <StudioWorkspaceHeader />
        <InstanceCrumb
          label="超长笔记本标题测试用于验证不会截断成单个汉字且不与全部学科按钮重叠"
          menuLabel="Notebooks"
          load={async () => []}
        />
      </PageChromeProvider>,
    );

    const crumbContainer = container.querySelector(
      '[data-header-layer="context"] > .min-w-0.flex-1.overflow-hidden',
    );
    expect(crumbContainer).not.toBeNull();

    const instanceTrigger = screen.getByRole("button", {
      name: /超长笔记本标题测试/,
    });
    expect(instanceTrigger.parentElement?.className).toContain("min-w-[72px]");
    expect(instanceTrigger.parentElement?.className).toContain("max-w-[240px]");

    const surfaceCss = fs.readFileSync(
      path.join(process.cwd(), "app", "workspace-surfaces.css"),
      "utf8",
    );
    expect(surfaceCss).toMatch(
      /\.dt-page-bar-instance\s*\{[^}]*min-width:\s*72px;[^}]*max-width:\s*240px;/,
    );
  });

  it("uses 1-word short labels on 56px rail with full names in aria-label and removes title on collapse toggle", async () => {
    expect(PRIMARY_NAV.map((e) => e.label)).toEqual([
      "Home",
      "Courses",
      "Review",
      "Library",
      "Lab",
      "Notes",
    ]);

    await act(async () => {
      render(
        <AppShellProvider>
          <ClassicSidebarShell showSessions={false} />
        </AppShellProvider>,
      );
      await vi.dynamicImportSettled();
    });

    const railNav = within(
      screen.getByRole("navigation", { name: "navigation.categories" }),
    );
    const railLabels = Array.from(
      railNav
        .getAllByRole("link")
        .map((link) => link.querySelector(".dt-studio-rail-label")?.textContent),
    );
    expect(railLabels).toEqual(["Home", "Courses", "Review", "Library", "Lab", "Notes"]);
    expect(screen.getByRole("link", { name: "Settings" })).toHaveTextContent("Settings");

    const toggleBtn = screen.getByRole("button", { name: /sidebar/i });
    expect(toggleBtn).not.toHaveAttribute("title");
  });

  it("does not overwrite explicit local zh language with server default en during settings hydration", async () => {
    localStorage.setItem("deeptutor-language", "zh");
    localStorage.setItem("deeptutor-response-language", "zh");

    function Probe() {
      const shell = useAppShell();
      const settings = useSettings();
      return (
        <div>
          <span data-testid="shell-lang">{shell.language}</span>
          <span data-testid="settings-lang">{settings.language}</span>
          <span data-testid="settings-loading">{String(settings.settingsLoading)}</span>
        </div>
      );
    }

    render(
      <AppShellProvider>
        <SettingsProvider>
          <Probe />
        </SettingsProvider>
      </AppShellProvider>,
    );

    await waitFor(() => {
      expect(screen.getByTestId("settings-loading")).toHaveTextContent("false");
    });
    expect(screen.getByTestId("shell-lang")).toHaveTextContent("zh");
    expect(screen.getByTestId("settings-lang")).toHaveTextContent("zh");
    expect(readStoredLanguage()).toBe("zh");
  });

  it("sets Tooltip delay >= 350ms, closes on route change, and removes redundant Tooltip wrappers on SettingsNav & NavigationRow", async () => {
    vi.useFakeTimers();

    render(
      <Tooltip label="Helpful tip">
        <button type="button">Trigger</button>
      </Tooltip>,
    );

    const trigger = screen.getByRole("button", { name: "Trigger" });
    fireEvent.pointerEnter(trigger.parentElement!, { pointerType: "mouse" });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(250);
    });
    // Still hidden before 350ms delay elapses
    expect(document.body.querySelector('[role="tooltip"]:not(.sr-only)')).toBeNull();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(150);
      await vi.dynamicImportSettled();
    });
    expect(document.body.querySelector('[role="tooltip"]:not(.sr-only)')).not.toBeNull();

    // Route change event dismisses active tooltip
    act(() => {
      window.dispatchEvent(new CustomEvent("dt:route-change"));
    });
    expect(document.body.querySelector('[role="tooltip"]:not(.sr-only)')).toBeNull();
    vi.useRealTimers();

    // Visible-label nav items no longer wrap in Tooltip
    const settingsNavSrc = fs.readFileSync(
      path.join(process.cwd(), "components", "settings", "SettingsNav.tsx"),
      "utf8",
    );
    expect(settingsNavSrc).not.toContain("<Tooltip");
    const navPrimitivesSrc = fs.readFileSync(
      path.join(process.cwd(), "components", "sidebar", "NavigationPrimitives.tsx"),
      "utf8",
    );
    expect(navPrimitivesSrc).not.toContain("<Tooltip");

    render(
      <SettingsAccessProvider>
        <SettingsNav />
      </SettingsAccessProvider>,
    );
    expect(await screen.findByTestId("settings-core-nav")).toBeInTheDocument();
    render(<NavigationRow href="/notebooks" label="Notebooks" />);
  });

  it("renders visible label on WebDAV master Toggle and keeps single Close button in embedded LLM wizard", async () => {
    render(<WebDavSettings />);
    const masterToggle = await screen.findByTestId("webdav-enable-toggle");
    const labelledById = masterToggle.getAttribute("aria-labelledby");
    expect(labelledById).toBeTruthy();
    expect(document.getElementById(labelledById!)).toHaveTextContent(
      "mobileSync.webdavEnable",
    );

    cleanup();
    render(
      <AppShellProvider>
        <SettingsProvider>
          <LlmSettingsPage />
        </SettingsProvider>
      </AppShellProvider>,
    );

    await waitFor(() => {
      expect(screen.getByTestId("first-run-model-wizard")).toBeInTheDocument();
    });
    // Only the wizard's single Close button is shown; outer toggle button is hidden while wizard is open
    expect(screen.queryByTestId("llm-quick-connect-toggle")).toBeNull();
    expect(screen.getByTestId("wizard-close-btn")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("wizard-close-btn"));
    expect(screen.queryByTestId("first-run-model-wizard")).toBeNull();
    expect(screen.getByTestId("llm-quick-connect-toggle")).toBeInTheDocument();
  });

  it("keeps ThemePreviewCard only in AppearanceSettingsSection, moves FamilyProfiles to SettingsOverview, and removes raw model IDs from local_packs.json", () => {
    const overviewSrc = fs.readFileSync(
      path.join(process.cwd(), "components", "settings", "SettingsOverview.tsx"),
      "utf8",
    );
    const appearanceSrc = fs.readFileSync(
      path.join(
        process.cwd(),
        "features",
        "settings",
        "sections",
        "AppearanceSettingsSection.tsx",
      ),
      "utf8",
    );
    expect(overviewSrc).not.toContain("ThemePreviewCard");
    expect(overviewSrc).toContain("LazyFamilyProfilesSettingsCard");
    expect(appearanceSrc).toContain("ThemePreviewCard");
    expect(appearanceSrc).not.toContain("LazyFamilyProfilesSettingsCard");

    const localPacks = JSON.parse(
      fs.readFileSync(
        path.join(process.cwd(), "..", "deeptutor", "services", "voice", "local_packs.json"),
        "utf8",
      ),
    ) as {
      packs: Array<{ pack_id: string; display_name: { zh: string; en: string } }>;
    };
    const kokoro = localPacks.packs.find((p) => p.pack_id === "kokoro-v1.1-zh-q8");
    const qwen = localPacks.packs.find((p) => p.pack_id === "qwen3-tts-12hz-0.6b");
    expect(kokoro).toBeDefined();
    expect(qwen).toBeDefined();
    expect(kokoro?.display_name.en).not.toMatch(/Kokoro|Quantized/i);
    expect(kokoro?.display_name.zh).not.toMatch(/Kokoro|量化/i);
    expect(qwen?.display_name.en).not.toMatch(/Qwen3-TTS-12Hz-0\.6B/i);
    expect(qwen?.display_name.zh).not.toMatch(/Qwen3-TTS-12Hz-0\.6B/i);
  });
});
