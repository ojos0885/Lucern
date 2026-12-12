import { readFileSync } from "node:fs";
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { hydrateDesktopShellBridge, resetStudioChromeForTest } from "@/lib/studio-chrome";
import LearningBrowserPage from "@/components/reading/library/LearningBrowser";
import type { BrowserDiagnostics, LearningBrowserState } from "@/lib/learning-browser";

const mocks = vi.hoisted(() => ({
  push: vi.fn(),
  command: vi.fn(),
  importVideo: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.push }),
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("@/lib/reading-workspace-api", () => ({
  openVideoStudy: mocks.importVideo,
  videoStudyLookup: async () => ({ saved: false }),
}));

vi.mock("@/hooks/useVideoLearningText", () => ({
  useVideoLearningText: () => (key: string, values?: Record<string, string | number>) =>
    values ? `${key}:${JSON.stringify(values)}` : key,
}));

const sampleDiagnostics: BrowserDiagnostics = {
  overall: "degraded",
  strategy: "auto",
  active_route: "direct",
  active_port: null,
  fallback_active: true,
  latency_ms: 285,
  error_code: null,
  local_proxy_ports: [7897],
  system_proxy_configured: false,
  gateway_mode: "local_proxy",
  checks: [
    { id: "backend_auth", status: "ok", latency_ms: 1, detail_code: "ok" },
    { id: "gateway_service", status: "warn", detail_code: "local_proxy_mode" },
    { id: "local_proxy", status: "ok", detail_code: "local_ports_detected" },
    { id: "youtube_reachability", status: "ok", latency_ms: 285, detail_code: "youtube_ok" },
  ],
};

const okState: LearningBrowserState = {
  url: "https://www.youtube.com/",
  title: "YouTube",
  loading: false,
  canGoBack: false,
  canGoForward: false,
  error: "",
  network: "direct",
  activeRoute: "direct",
  fallbackActive: false,
  filteredCount: 4,
  filters: { politics: true, entertainment: true, reveal: false },
  video: null,
};

describe("LearningBrowser R57 layout safe-inset & Browser Doctor", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        disconnect() {}
      },
    );
    (window as Window & { deeptutorDesktop?: unknown }).deeptutorDesktop = {
      platform: "win32",
      hasTitleBarOverlay: true,
    };
    window.learningBrowser = {
      command: mocks.command,
      onState: () => () => {},
    };
  });

  afterEach(() => {
    cleanup();
    resetStudioChromeForTest();
    delete window.learningBrowser;
    delete (window as Window & { deeptutorDesktop?: unknown }).deeptutorDesktop;
    vi.unstubAllGlobals();
  });

  it("reserves desktop titleBarOverlay safe right inset on row 1 and opens resident self-check panel", async () => {
    mocks.command.mockImplementation(async (action: string) => {
      if (action === "diagnose") {
        return { ok: true, state: okState, diagnostics: sampleDiagnostics };
      }
      return { ok: true, state: okState };
    });

    hydrateDesktopShellBridge();
    const { container } = render(
      <>
        <style>{readFileSync("app/studio-shell.css", "utf8")}</style>
        <LearningBrowserPage />
      </>,
    );
    const titlebarForm = container.querySelector('form[data-desktop-titlebar="true"]')!;
    expect(getComputedStyle(titlebarForm).paddingInlineEnd).toBe("144px");
    (window as Window & { deeptutorDesktop?: unknown }).deeptutorDesktop = {
      platform: "win32", hasTitleBarOverlay: false,
    };
    hydrateDesktopShellBridge();
    expect(getComputedStyle(titlebarForm).paddingInlineEnd).not.toBe("144px");

    const trigger = screen.getByTestId("browser-doctor-trigger");
    fireEvent.click(trigger);

    const panel = await screen.findByTestId("browser-doctor-panel");
    expect(panel).toBeVisible();
    await waitFor(() => {
      expect(panel.textContent).toContain("127.0.0.1:7897");
    });
  });

  it("renders inline diagnostic recovery card on load failure and runs 1-click auto-repair", async () => {
    const failedState: LearningBrowserState = {
      ...okState,
      error: "browser_load_failed",
      errorDetail: "ERR_TIMED_OUT (-118)",
    };

    mocks.command.mockImplementation(async (action: string) => {
      if (action === "diagnose") {
        return {
          ok: true,
          state: failedState,
          diagnostics: { ...sampleDiagnostics, overall: "unreachable", error_code: "timeout" },
        };
      }
      if (action === "repair") {
        return {
          ok: true,
          state: { ...okState, fallbackActive: true },
          repair: {
            repaired: true,
            actions_taken: ["switched_to_direct_tunnel"],
            diagnostics: sampleDiagnostics,
          },
        };
      }
      return { ok: true, state: failedState };
    });

    render(<LearningBrowserPage />);

    const recoveryCard = await screen.findByTestId("browser-error-recovery-card");
    expect(recoveryCard).toBeVisible();
    expect(recoveryCard.textContent).toContain("ERR_TIMED_OUT (-118)");

    fireEvent.click(screen.getByTestId("browser-doctor-repair-btn"));

    await waitFor(() => {
      expect(mocks.command).toHaveBeenCalledWith(
        "repair",
        expect.objectContaining({ url: "https://www.youtube.com/" }),
      );
    });
    await waitFor(() => {
      expect(screen.queryByTestId("browser-error-recovery-card")).toBeNull();
    });
  });
});
