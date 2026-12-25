import fs from "node:fs";
import path from "node:path";
import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CommandPalette } from "@/components/sidebar/CommandPalette";
import { WikiBookOverview } from "@/features/wiki/components/WikiBookOverview";
import ReactiveNotebookLab from "@/components/visualize/ReactiveNotebookLab";
import { LocalModelAdvisorStep } from "@/components/chat/home/onboarding/LocalModelAdvisorStep";
import { VersionBadge } from "@/components/sidebar/VersionBadge";
import workbooks from "@/lib/sample-workbooks.json";

const WEB_ROOT = path.resolve(__dirname, "..", "..");

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
  usePathname: () => "/settings/general",
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      typeof opts?.defaultValue === "string" ? opts.defaultValue : key,
    i18n: { language: "zh", resolvedLanguage: "zh" },
  }),
}));

vi.mock("@/features/capabilities/useCapabilityCatalog", () => ({
  useCapabilityFilter: () => () => true,
}));
vi.mock("@/hooks/useLearningIndex", () => ({
  useLearningIndex: () => ({ sources: { books: [], mastery: [], reading: [], watching: [], practice: [] } }),
}));
vi.mock("@/hooks/useAuthStatus", () => ({
  useAuthStatus: () => ({ enabled: false }),
}));
vi.mock("@/hooks/useModules", () => ({
  useModules: () => ({ available: () => true }),
}));
vi.mock("@/lib/study-style", () => ({
  useLabsExtensionsEnabled: () => false,
  useStudyStyleMode: () => "pure",
}));
vi.mock("@/features/pedagogy/store/cognitive-profile-store", () => ({
  useCognitiveProfile: () => ({ effectiveUiPreset: "exam_prep" }),
}));
vi.mock("@/features/desktop-os/bridge", () => ({
  getLucernDesktopBridge: () => null,
  useDesktopOsPopoutAvailable: () => false,
}));
vi.mock("@/lib/workspaces-api", () => ({
  listWorkspaces: vi.fn(async () => []),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  delete (window as unknown as { deeptutorDesktop?: unknown }).deeptutorDesktop;
});

describe("Lucern v1.4.5 pre-beta blocker & micro-polish fixes", () => {
  it("1) fixes HKUDS/DeepTutor upstream attribution and adds Microsoft Store update copy in both locales", () => {
    const zhApp = JSON.parse(
      fs.readFileSync(path.join(WEB_ROOT, "locales", "zh", "app.json"), "utf8"),
    ) as Record<string, string>;
    const enApp = JSON.parse(
      fs.readFileSync(path.join(WEB_ROOT, "locales", "en", "app.json"), "utf8"),
    ) as Record<string, string>;

    expect(zhApp["about.upstreamCreditTitle"]).toBe("开源基础致谢 · HKUDS/DeepTutor");
    expect(zhApp["about.upstreamCreditDescription"]).toContain("DeepTutor");
    expect(enApp["about.upstreamCreditTitle"]).toBe("Open-source foundation · HKUDS/DeepTutor");
    expect(enApp["about.upstreamCreditDescription"]).toContain("DeepTutor");
    expect(zhApp["privateUpdates.storeCheckBtn"]).toContain("Microsoft Store");
    expect(enApp["privateUpdates.storeCheckBtn"]).toContain("Microsoft Store");
  });

  it("2) VersionBadge suppresses false GitHub update red dot when storeManaged is true", async () => {
    (window as unknown as { deeptutorDesktop?: unknown }).deeptutorDesktop = {
      updateCapabilities: vi.fn(async () => ({
        mode: "bundled",
        platform: "win32",
        arch: "x64",
        shellVersion: "1.4.5",
        coreVersion: "1.4.5",
        runtimeHotSwitch: false,
        silentInstaller: false,
        storeManaged: true,
        storeUpdatesUri: "ms-windows-store://downloadsandupdates",
      })),
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(
          JSON.stringify({
            current_version: "1.4.5",
            check_enabled: true,
            checked_at: "2026-12-25T00:00:00Z",
            cached: false,
            check_error: "",
            update_available: true,
            release: null,
            repository: {
              repository: "ojos0885/Lucern",
              url: "https://github.com/ojos0885/Lucern",
              branch: "main",
              current_revision: "a".repeat(40),
              latest_revision: "b".repeat(40),
              comparison: "behind",
              dirty: false,
              compare_url: "",
              checked: true,
            },
            installation: { mode: "unknown", automatic_update: false, command: "", reason: "" },
            launcher_managed: false,
            is_admin: true,
            job: null,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      ),
    );

    const { container } = render(<VersionBadge />);
    await waitFor(() => {
      const dot = container.querySelector("[data-version-status]");
      expect(dot?.getAttribute("data-version-status")).toBe("current");
    });
    vi.unstubAllGlobals();
  });

  it("3) LocalModelAdvisorStep disables Start Engine until model pack is downloaded and prioritizes Download CTA", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/api/local-llama/status")) {
          return new Response(
            JSON.stringify({
              hardware: { tier: 2, recommended_pack: "qwen3-4b-q4", label: "Tier 2" },
              supervisor: { state: "stopped" },
              packs: [{ id: "qwen3-4b-q4", name: "Qwen3 4B", runtime_state: { status: "not_installed" } }],
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
      }),
    );

    render(
      <LocalModelAdvisorStep
        probe={null}
        refresh={vi.fn(async () => {})}
        onReady={vi.fn()}
      />,
    );

    const installBtn = await screen.findByTestId("wizard-llama-install-btn");
    const startBtn = screen.getByTestId("wizard-llama-start-btn");
    expect(installBtn).not.toBeDisabled();
    expect(startBtn).toBeDisabled();
    vi.unstubAllGlobals();
  });

  it("4) CommandPalette closes on global window Escape when focus is outside dialog and drops legacy domain labels", () => {
    const onClose = vi.fn();
    render(
      <CommandPalette
        open={true}
        onClose={onClose}
        allowedSurfaces={null}
        sessions={[]}
        onNewChat={vi.fn()}
      />,
    );

    // Move focus outside the dialog to simulate Settings focus shift
    (document.body as HTMLElement).focus();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);

    const details = Array.from(document.querySelectorAll(".dt-palette-detail")).map(
      (el) => el.textContent?.trim() ?? "",
    );
    expect(details).not.toContain("研读室");
    expect(details).not.toContain("记忆与精练");
  });

  it("5) ReactiveNotebookLab keeps + 添加单元 non-wrapping and WikiBookOverview starts with section ①", () => {
    render(
      <ReactiveNotebookLab
        editable
        embeddedInShell
        onPayloadChange={vi.fn()}
        payload={{
          title: "简谐振子能量守恒",
          controls: [{ name: "k", label: "k", min: 1, max: 10, step: 1, initial: 4 }],
          cells: [{ id: "c1", title: "角频率", outputVar: "w", expr: "sqrt(k)", code: "w = sqrt(k)" }],
        }}
      />,
    );

    const addBtn = screen.getByRole("button", { name: "添加单元" });
    expect(addBtn.className).toContain("shrink-0");
    expect(addBtn.className).toContain("whitespace-nowrap");
    expect(screen.getByText("1 单元 · 离线实时重算")).toBeInTheDocument();

    cleanup();

    render(
      <WikiBookOverview
        compiledMd="- [[books/demo/s1|第一章]] (`p.1–5`)"
        onNavigateWikilink={vi.fn()}
      />,
    );
    expect(screen.getByRole("heading", { level: 2 }).textContent).toMatch(/^①\s+教材章节目录/);
  });

  it("6) sample-workbooks.json reflects actual interactive preview without broken right-pane promises, and ChatMessageList handles 429/402 via Next Link", () => {
    for (const pack of Object.values(workbooks)) {
      expect(pack.zh.reflection).not.toContain("右侧伴读里");
    }

    const chatListSrc = fs.readFileSync(
      path.join(WEB_ROOT, "features", "chat", "messages", "ChatMessageList.tsx"),
      "utf8",
    );
    expect(chatListSrc).toContain("isRateLimitOrQuotaError");
    expect(chatListSrc).toContain("httpStatus === 429");
    expect(chatListSrc).toContain("httpStatus === 402");
    expect(chatListSrc).not.toContain('<a\n          href="/settings/llm"');

    const providersSrc = fs.readFileSync(
      path.join(WEB_ROOT, "components", "settings", "ProvidersWorkspace.tsx"),
      "utf8",
    );
    expect(providersSrc).toContain("providers-empty-quickstart");
    expect(providersSrc).toContain("EMPTY_QUICKSTART_PROVIDERS");
  });
});
