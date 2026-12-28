import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  hydrateStudioChrome,
  resetStudioChromeForTest,
} from "@/lib/studio-chrome";
import { setTheme } from "@/lib/theme";
import { resolveDesktopThemePalette } from "../../apps/desktop/src/theme-palettes.mjs";

const DESKTOP_ROOT = path.resolve(process.cwd(), "../apps/desktop/src");

it("recognizes a retry button directly under the desktop shell's main element", () => {
  // Web CI installs no Electron. Load the shell through Node so the native
  // image decoder stays lazy while jsdom checks the production selector.
  const loadDesktop = createRequire(import.meta.url);
  const { DESKTOP_USABLE_SELECTOR } = loadDesktop(path.join(DESKTOP_ROOT, "content-ready.mjs"));
  const root = document.createElement("div");
  root.innerHTML = '<main class="dt-app-main"><button>Retry</button></main>';
  expect(root.querySelector(DESKTOP_USABLE_SELECTOR)).toBe(root.querySelector("button"));
});

afterEach(() => {
  resetStudioChromeForTest();
  delete (window as Window & { deeptutorDesktop?: unknown }).deeptutorDesktop;
  localStorage.clear();
  document.documentElement.className = "";
  delete document.documentElement.dataset.theme;
  delete document.documentElement.dataset.themeMode;
});

describe("Phase 4 Desktop Shell (F4-1..F4-3)", () => {
  it("F4-1: resolves active palettes, migrates retired palettes, and honours System pairings for Electron chrome", () => {
    for (const theme of ["snow", "study", "light", "glass", "glacier", "gemini"]) {
      expect(resolveDesktopThemePalette({ theme })).toMatchObject({
        theme: "light", bg: "#f7f5f0", fg: "#1e1b18", primary: "#a84b18",
      });
    }
    expect(resolveDesktopThemePalette({ theme: "dark" })).toMatchObject({
      theme: "dark", bg: "#181614", fg: "#ede9e2", primary: "#e0834f",
    });
    const preferences = { theme: "system", system_light_theme: "glacier", system_dark_theme: "dark" };
    expect(resolveDesktopThemePalette(preferences, false).theme).toBe("light");
    expect(resolveDesktopThemePalette(preferences, true).theme).toBe("dark");
  });

  it("F4-1 & F4-3: canonical desktop shell files wire two-theme close-panel and studio overlay layout", () => {
    const preload = fs.readFileSync(path.join(DESKTOP_ROOT, "learning-browser-preload.cjs"), "utf8");
    const closeCss = fs.readFileSync(path.join(DESKTOP_ROOT, "close-panel.css"), "utf8");
    const closeJs = fs.readFileSync(path.join(DESKTOP_ROOT, "close-panel.mjs"), "utf8");
    const studioCss = fs.readFileSync(path.join(process.cwd(), "app/studio-shell.css"), "utf8");

    expect(preload).toContain("learningBrowser");
    expect(closeJs).toContain("resolveDesktopThemePalette");
    expect(closeCss).toContain(':root[data-theme="light"]');
    expect(closeCss).toContain("--bg: #f7f5f0");
    expect(closeCss).toContain(':root[data-theme="dark"]');
    expect(studioCss).toContain("padding-inline-end: 144px");
    expect(studioCss).toContain('data-desktop-overlay="true"');
  });

  it("F4-3: hydrateStudioChrome activates desktop shell attributes and pushes live theme changes over IPC", () => {
    const setTitleBarTheme = vi.fn();
    (window as Window & { deeptutorDesktop?: unknown }).deeptutorDesktop = {
      platform: "win32",
      hasTitleBarOverlay: true,
      setTitleBarTheme,
    };

    setTheme("light");
    hydrateStudioChrome();

    expect(document.documentElement.getAttribute("data-desktop-shell")).toBe("true");
    expect(document.documentElement.getAttribute("data-desktop-overlay")).toBe("true");
    expect(setTitleBarTheme).toHaveBeenCalledWith("light");

    setTheme("dark");
    expect(setTitleBarTheme).toHaveBeenCalledWith("dark");
  });
});
