import fs from "node:fs";
import path from "node:path";
import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import zhApp from "@/locales/zh/app.json";
import ContinueLearning from "@/components/chat/home/ContinueLearning";
import SettingsMain from "@/components/settings/SettingsMain";
import { apiFetch } from "@/lib/api";
import { invalidateClientCache } from "@/lib/client-cache";
import { setUnifiedDueCount } from "@/lib/closed-loop-events";
import { updateRecoveryPrincipal } from "@/lib/recovery-principal";
import { resetStudioChromeForTest } from "@/lib/studio-chrome";

vi.mock("@/lib/api", () => ({
  apiFetch: vi.fn(),
  apiUrl: (p: string) => p,
}));

vi.mock("next/navigation", () => ({
  usePathname: () => "/settings/general",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      const base = typeof opts?.defaultValue === "string" ? opts.defaultValue : key;
      return base.replace(/\{\{(\w+)\}\}/g, (_, k) => String(opts?.[k] ?? k));
    },
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/features/settings/store/SettingsStore", () => ({
  useSettings: () => ({
    hasUnsavedChanges: false,
    applyCatalogWithResult: vi.fn().mockResolvedValue(true),
    saving: false,
    applying: false,
    toast: "",
    setActiveSection: vi.fn(),
  }),
}));

vi.mock("@/components/settings/SettingsNav", () => ({ default: () => null }));
vi.mock("@/components/settings/SettingsToolbar", () => ({ SettingsToolbar: () => null }));
vi.mock("@/components/settings/SettingsLoadStatusBanner", () => ({
  SettingsLoadStatusBanner: () => null,
}));
vi.mock("@/components/sidebar/CommandPalette", () => ({
  CommandPalette: ({ open }: { open: boolean }) =>
    open ? <div data-testid="settings-command-palette-stub">Palette Open</div> : null,
}));
vi.mock("@/features/course-study/StudyResume", () => ({
  default: ({ fallback }: { fallback?: React.ReactNode }) => <>{fallback ?? null}</>,
}));

const WEB_ROOT = process.cwd();

describe("Wave B: Unified naming, shell geometry, Settings Ctrl+K, Home resume, and plain copy", () => {
  beforeEach(() => {
    localStorage.clear();
    invalidateClientCache("navigation:");
    setUnifiedDueCount(0);
    updateRecoveryPrincipal({ enabled: false, authenticated: true, user_id: "waveb-student" });
    vi.mocked(apiFetch).mockReset();
    if (!HTMLElement.prototype.scrollTo) {
      Object.defineProperty(HTMLElement.prototype, "scrollTo", {
        configurable: true,
        value: vi.fn(),
      });
    }
  });

  afterEach(() => {
    cleanup();
    setUnifiedDueCount(0);
    updateRecoveryPrincipal(null);
    resetStudioChromeForTest();
    vi.restoreAllMocks();
  });

  it("unifies primary zh module names and eliminates PRD/engineering jargon", () => {
    expect(zhApp["Home"]).toBe("首页");
    expect(zhApp["navigation.home"]).toBe("首页");
    expect(zhApp["Mastery Path"]).toBe("课程");
    expect(zhApp["Practice"]).toBe("复习");
    expect(zhApp["Immersive Reading"]).toBe("资料库");
    expect(zhApp["Materials"]).toBe("资料库");
    expect(zhApp["Notebooks"]).toBe("笔记");

    // Rule 03 plain student copy checks
    expect(zhApp["reviewWorkbench.hero.safeDrGuardTag"]).not.toContain("DR");
    expect(zhApp["closedLoop.pedagogyAutoDesc"]).not.toContain("轻摩擦");
    expect(zhApp["readingSpeed.experience.badge"]).not.toContain("零思考");
    expect(zhApp["v130DrillTree.depthAdvisory"]).not.toContain("上下文膨胀");
    expect(zhApp["v130DrillTree.nodeCount"]).not.toContain("节点");
    expect(zhApp["v130DrillTree.replyToParent"]).not.toContain("父节点");
    expect(zhApp["v130DrillTree.rateLimitedError"]).not.toContain("429");
    expect(zhApp["offlineOcr.bannerReadyBadge"]).not.toContain("$0");
    expect(zhApp["offlineOcr.savedToWikiToast"]).not.toContain("不影响掌握度");
    expect(zhApp["offlineOcr.saveToWikiBtn"]).not.toContain("Wiki");
  });

  it("resets folded exact header divider/padding and reserves composer tray grip gutter in CSS", () => {
    const surfaceCss = fs.readFileSync(path.join(WEB_ROOT, "app", "workspace-surfaces.css"), "utf8");
    const warmCss = fs.readFileSync(path.join(WEB_ROOT, "app", "warm-paper.css"), "utf8");
    const shellCss = fs.readFileSync(path.join(WEB_ROOT, "app", "studio-shell.css"), "utf8");

    expect(surfaceCss).toMatch(/padding-block-end:\s*0;\s*border-block-end:\s*0;/);
    expect(warmCss).toMatch(
      /main:has\(\.dt-page-bar\[data-exact\]\)\s*\.dt-page-header\[data-level="1"\]:not\(:has\(>\s*\[data-page-actions\]\)\)/,
    );
    expect(surfaceCss).toContain("--dt-tray-travel: 34px;");
    expect(surfaceCss).toMatch(/padding:\s*calc\(var\(--dt-tray-tuck\)\s*\+\s*3px\)\s+8px\s+11px;/);
    expect(surfaceCss).toMatch(/\.dt-tray-grip-anchor\s*\{[^}]*bottom:\s*0;/);
    expect(shellCss).toMatch(/\.dt-studio-rail\s*\{[^}]*width:\s*68px;/);
  });

  it("opens global CommandPalette inside SettingsMain on Ctrl+K and via header trigger", async () => {
    render(
      <SettingsMain>
        <p>General settings</p>
      </SettingsMain>,
    );

    expect(screen.queryByTestId("settings-command-palette-stub")).toBeNull();

    // Ctrl+K opens CommandPalette inside Settings
    await act(async () => {
      fireEvent.keyDown(window, { key: "k", code: "KeyK", ctrlKey: true });
    });
    expect(await screen.findByTestId("settings-command-palette-stub")).toBeInTheDocument();

    // Ctrl+K toggles closed
    await act(async () => {
      fireEvent.keyDown(window, { key: "k", code: "KeyK", ctrlKey: true });
    });
    await waitFor(() => {
      expect(screen.queryByTestId("settings-command-palette-stub")).toBeNull();
    });

    // Clicking the Settings header search trigger opens it too
    await act(async () => {
      fireEvent.click(screen.getByTestId("settings-search-trigger"));
    });
    expect(await screen.findByTestId("settings-command-palette-stub")).toBeInTheDocument();
  });

  it("ContinueLearning resumeOnly surfaces video timestamp, recent chat, and due-review chip", async () => {
    setUnifiedDueCount(7);
    vi.mocked(apiFetch).mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        resume: {
          workspace_id: "ws-video",
          saved_at: 1700000000,
          material: {
            material_id: "vid-1",
            title: "MIT 18.06 Lecture 4",
            render_mode: "video",
            page: 0,
            total_pages: 0,
          },
          progress: { kind: "time", seconds: 64, duration_seconds: 748 },
        },
        session: null,
      }),
    } as Response);

    const view = render(<ContinueLearning resumeOnly />);
    expect(await screen.findByText("01:04 / 12:28")).toBeInTheDocument();
    expect(screen.getByTestId("home-resume-due-chip")).toHaveAttribute("href", "/learning/practice");
    expect(screen.getByTestId("home-resume-due-chip").textContent).toContain("7");
    view.unmount();

    // Recent chat fallback when there is no saved material
    invalidateClientCache("navigation:");
    setUnifiedDueCount(0);
    vi.mocked(apiFetch).mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        resume: null,
        session: { session_id: "sess-99", title: "拉格朗日中值定理证明" },
      }),
    } as Response);

    render(<ContinueLearning resumeOnly />);
    const sessionLink = await screen.findByRole("link");
    expect(sessionLink).toHaveAttribute("href", "/chat/sess-99");
    expect(sessionLink.textContent).toContain("拉格朗日中值定理证明");
  });
});
