import fs from "node:fs";
import path from "node:path";
import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import ThemeScript from "@/components/ThemeScript";
import VisualizationViewer from "@/components/visualize/VisualizationViewer";
import AppearanceSettingsPage from "@/features/settings/sections/AppearanceSettingsSection";
import { SettingsProvider, useSettings } from "@/features/settings/store/SettingsStore";
import { UiSettingsProvider } from "@/features/settings/store/UiSettingsProvider";
import {
  PROSE_FONT_STORAGE_KEY,
  SYSTEM_DARK_THEME_STORAGE_KEY,
  SYSTEM_LIGHT_THEME_STORAGE_KEY,
  THEME_STORAGE_KEY,
  initializeTheme,
  saveProseFont,
  saveSystemThemePairing,
  setTheme,
} from "@/lib/theme";
import type { VisualizeCanvasResult } from "@/lib/visualize-types";

const mocks = vi.hoisted(() => ({ fetch: vi.fn() }));

vi.mock("@/lib/api", () => ({
  apiUrl: (s: string) => s,
  apiFetch: (...args: unknown[]) => mocks.fetch(...args),
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("next/dynamic", () => ({ default: () => () => null }));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (k: string) => k, i18n: { language: "en" } }),
}));
vi.mock("@/context/AppShellContext", () => ({
  useAppShell: () => ({
    codeBlockTheme: "github",
    codeBlockShowLineNumbers: false,
    codeBlockWrapLongLines: false,
  }),
}));
vi.mock("@/lib/llm-options", () => ({ invalidateLLMOptionsCache: vi.fn() }));

function installColorScheme(initialDark: boolean) {
  let dark = initialDark;
  const listeners = new Set<(event: { matches: boolean; media: string }) => void>();
  const query = "(prefers-color-scheme: dark)";
  const media = {
    get matches() {
      return dark;
    },
    media: query,
    onchange: null,
    addListener(fn: (e: { matches: boolean; media: string }) => void) {
      listeners.add(fn);
    },
    removeListener(fn: (e: { matches: boolean; media: string }) => void) {
      listeners.delete(fn);
    },
    addEventListener(_type: string, fn: (e: { matches: boolean; media: string }) => void) {
      listeners.add(fn);
    },
    removeEventListener(_type: string, fn: (e: { matches: boolean; media: string }) => void) {
      listeners.delete(fn);
    },
    dispatchEvent: () => false,
    setDark(next: boolean) {
      dark = next;
      for (const fn of [...listeners]) fn({ matches: next, media: query });
    },
  };
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    value: (requested: string) =>
      requested === query
        ? media
        : {
            matches: false,
            media: requested,
            onchange: null,
            addListener() {},
            removeListener() {},
            addEventListener() {},
            removeEventListener() {},
            dispatchEvent: () => false,
          },
  });
  return media;
}

function makeHtmlResult(html: string): VisualizeCanvasResult {
  return {
    schema_version: "1.0",
    response: "",
    render_type: "html",
    renderer: {
      id: "html",
      version: "1.0",
      target: "native",
      native_renderer: "html",
      entry_url: "",
    },
    payload: { format: "html", data: html },
    presentation: {
      title: "Interactive Plot",
      description: "",
      alt_text: "",
      aspect_ratio: "16:9",
    },
    interaction: { events: [] },
    fallback: {},
    code: { language: "html", content: html },
    analysis: {
      render_type: "html",
      description: "",
      data_description: "",
      chart_type: "",
      visual_elements: [],
      rationale: "",
    },
    review: { optimized_code: "", changed: false, review_notes: "" },
  };
}

afterEach(() => {
  cleanup();
  localStorage.clear();
  document.documentElement.className = "";
  delete document.documentElement.dataset.theme;
  delete document.documentElement.dataset.themeMode;
  delete document.documentElement.dataset.proseFont;
});

describe("Phase 3 Studio (F3-1..F3-4)", () => {
  it("F3-1: bridges host theme switches via postMessage without rewriting iframe srcdoc", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("<style data-dt-katex></style>"));
    installColorScheme(false);
    setTheme("light");
    const { container } = render(
      <VisualizationViewer
        result={makeHtmlResult("<!doctype html><html><head></head><body><div>Graph</div></body></html>")}
      />,
    );
    const iframe = container.querySelector("iframe[title='HTML visualization']") as HTMLIFrameElement;
    expect(iframe).toBeTruthy();
    await waitFor(() => expect(iframe.srcdoc).toContain("data-dt-bridge"));

    let srcdocWrites = 0;
    let currentSrcdoc = iframe.srcdoc;
    Object.defineProperty(iframe, "srcdoc", {
      configurable: true,
      get: () => currentSrcdoc,
      set: (value: string) => {
        srcdocWrites += 1;
        currentSrcdoc = value;
      },
    });
    expect(currentSrcdoc).toContain('<meta name="color-scheme" content="light" data-dt-color-scheme>');
    expect(currentSrcdoc).toContain("dt:theme-change");
    expect(currentSrcdoc).toContain(":where(html[data-dt-theme-follow=\"true\"] body)");

    const postMessage = vi.fn();
    Object.defineProperty(iframe, "contentWindow", {
      configurable: true,
      value: { postMessage },
    });

    act(() => {
      setTheme("dark");
      setTheme("light");
      setTheme("dark");
    });

    expect(srcdocWrites).toBe(0);
    expect(postMessage).toHaveBeenCalledTimes(3);
    expect(postMessage).toHaveBeenNthCalledWith(
      1,
      expect.objectContaining({ type: "dt:theme-change", mode: "dark", theme: "dark" }),
      "*",
    );
    expect(postMessage).toHaveBeenNthCalledWith(
      2,
      expect.objectContaining({ type: "dt:theme-change", mode: "light", theme: "light" }),
      "*",
    );
    expect(postMessage).toHaveBeenNthCalledWith(
      3,
      expect.objectContaining({ type: "dt:theme-change", mode: "dark", theme: "dark" }),
      "*",
    );
  });

  it("F3-2: ThemeScript and lib/theme apply custom System light/dark pairing and global prose font", () => {
    const media = installColorScheme(false);
    saveSystemThemePairing("light", "dark");
    saveProseFont("serif");
    setTheme("system");

    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("system");
    expect(document.documentElement.classList.contains("theme-light")).toBe(true);
    expect(document.documentElement.dataset.proseFont).toBe("serif");

    media.setDark(true);
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(document.documentElement.classList.contains("theme-light")).toBe(false);

    // Pre-hydration ThemeScript paints the same custom pairing and prose font
    document.documentElement.className = "";
    delete document.documentElement.dataset.theme;
    delete document.documentElement.dataset.proseFont;
    const view = render(<ThemeScript />);
    const code = view.container.querySelector("script")?.textContent ?? "";
    new Function(code)();
    view.unmount();

    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(document.documentElement.dataset.proseFont).toBe("serif");

    // initializeTheme re-attaches OS listener & paints stored prose font
    expect(initializeTheme()).toBe("dark");
  });

  describe("F3-2 Settings UI & C-1 contract", () => {
    let liveUi: Record<string, unknown>;
    let capturedSettings!: ReturnType<typeof useSettings>;

    function Capture() {
      const value = useSettings();
      React.useEffect(() => {
        capturedSettings = value;
      }, [value]);
      return null;
    }

    beforeEach(() => {
      installColorScheme(false);
      liveUi = {
        theme: "system",
        system_light_theme: "light",
        system_dark_theme: "dark",
        prose_font: "sans",
        language: "en",
        response_language: "en",
        content_font_scale: 100,
        content_line_spacing: "normal",
        code_block_theme: "github",
        code_block_show_line_numbers: false,
        code_block_wrap_long_lines: false,
      };
      mocks.fetch.mockReset();
      mocks.fetch.mockImplementation(async (url: string, init?: RequestInit) => {
        const method = init?.method ?? "GET";
        if (url === "/api/settings" && method === "GET") {
          return { ok: true, status: 200, json: async () => ({ ui: liveUi }) };
        }
        if (url === "/api/settings/display") {
          return { ok: true, status: 200, json: async () => liveUi };
        }
        if (url === "/api/settings/ui" && method === "PUT") {
          liveUi = { ...liveUi, ...JSON.parse(String(init?.body)) };
          return { ok: true, status: 200, json: async () => liveUi };
        }
        return { ok: true, status: 200, json: async () => ({}) };
      });
    });

    it("edits the active System pairing and global prose font, previews and persists immediately", async () => {
      // The normal AppShell bootstrap applies the saved preference before editing.
      setTheme("system");
      expect(document.documentElement.classList.contains("theme-light")).toBe(true);
      render(
        <SettingsProvider>
          <UiSettingsProvider>
            <Capture />
            <AppearanceSettingsPage />
          </UiSettingsProvider>
        </SettingsProvider>,
      );

      await waitFor(() => expect(capturedSettings.settingsLoading).toBe(false));

      const lightSelect = screen.getByLabelText("System light palette") as HTMLSelectElement;
      const darkSelect = screen.getByLabelText("System dark palette") as HTMLSelectElement;
      const prose = within(screen.getByRole("radiogroup", { name: "Learning prose font" }));
      const sans = prose.getByRole("radio", { name: /sans-serif/i });
      const serif = prose.getByRole("radio", { name: /study serif/i });
      const preview = screen.getByTestId("learning-text-preview");

      expect(lightSelect.value).toBe("light");
      expect(darkSelect.value).toBe("dark");
      expect(sans).toHaveAttribute("aria-checked", "true");
      expect(serif).toHaveAttribute("aria-checked", "false");
      expect(preview.getAttribute("data-prose-font")).toBe("sans");

      fireEvent.change(lightSelect, { target: { value: "dark" } });
      fireEvent.change(darkSelect, { target: { value: "light" } });
      fireEvent.keyDown(sans, { key: "ArrowRight" });
      expect(serif).toHaveFocus();
      expect(serif).toHaveAttribute("aria-checked", "true");
      expect(sans).toHaveAttribute("aria-checked", "false");

      expect(preview.getAttribute("data-prose-font")).toBe("serif");
      expect(preview.classList.contains("font-serif")).toBe(true);

      await waitFor(() => {
        expect(liveUi.system_light_theme).toBe("dark");
        expect(liveUi.system_dark_theme).toBe("light");
        expect(liveUi.prose_font).toBe("serif");
      });
      expect(localStorage.getItem(SYSTEM_LIGHT_THEME_STORAGE_KEY)).toBe("dark");
      expect(localStorage.getItem(SYSTEM_DARK_THEME_STORAGE_KEY)).toBe("light");
      expect(localStorage.getItem(PROSE_FONT_STORAGE_KEY)).toBe("serif");
      expect(document.documentElement.dataset.proseFont).toBe("serif");
      expect(document.documentElement.classList.contains("dark")).toBe(true);
    });
  });

  it("F3-3 & F3-4: ships paper grain, CJK serif stacks, dark smoothing, scroll stability, and reduced-motion styles", () => {
    const appDir = path.join(process.cwd(), "app");
    const studyCss = fs.readFileSync(path.join(appDir, "study.css"), "utf8");
    const paperCss = fs.readFileSync(path.join(appDir, "warm-paper.css"), "utf8");
    const typoCss = fs.readFileSync(path.join(appDir, "learning-typography.css"), "utf8");
    const globalsCss = fs.readFileSync(path.join(appDir, "globals.css"), "utf8");

    expect(studyCss).toContain("feTurbulence");
    expect(studyCss).toContain("0.032");
    expect(studyCss).toContain(':root[data-theme="light"] .dt-app-main');
    expect(studyCss).toContain("@media print");
    expect(paperCss).toContain(".theme-light");
    expect(paperCss).toContain("--paper-sidebar");

    expect(typoCss).toContain(':root[data-prose-font="serif"] .dt-learning-prose:not(.dt-reader-content)');
    expect(typoCss).toContain(".dark .dt-learning-prose:not(.dt-reader-content)");
    expect(typoCss).toContain("-webkit-font-smoothing: antialiased");
    expect(typoCss).toContain(":lang(zh-TW)");
    expect(typoCss).toContain(":lang(ja)");
    expect(typoCss).toContain(":lang(ko)");

    expect(globalsCss).toContain("scrollbar-gutter: stable");
    expect(globalsCss).toContain("overscroll-behavior: contain");
    expect(globalsCss).toContain("@supports (interpolate-size: allow-keywords)");
    expect(globalsCss).toContain("@media (pointer: coarse)");
    expect(globalsCss).toContain("@media (prefers-reduced-motion: reduce)");
  });
});
