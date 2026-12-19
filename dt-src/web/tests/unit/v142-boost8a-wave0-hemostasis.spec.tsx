import fs from "node:fs";
import path from "node:path";
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";

import { setTheme } from "@/lib/theme";
import LearningBackupSection from "@/features/settings/sections/LearningBackupSection";

const WEB_ROOT = path.resolve(__dirname, "..", "..");
const originalStartViewTransition = document.startViewTransition;

afterEach(() => {
  localStorage.clear();
  document.documentElement.className = "";
  document.documentElement.removeAttribute("data-theme");
  document.documentElement.removeAttribute("data-theme-switching");
  Object.defineProperty(document, "startViewTransition", {
    configurable: true,
    writable: true,
    value: originalStartViewTransition,
  });
  vi.restoreAllMocks();
});

describe("v1.4.2 Boost 8A Wave 0 — emergency hemostasis & static asset slimming", () => {
  it("sets and clears html[data-theme-switching] during ViewTransition theme switches", async () => {
    document.documentElement.classList.add("theme-light");
    document.documentElement.dataset.theme = "light";

    let attrInsideCallback: string | null = null;
    let resolveFinished!: () => void;
    const finished = new Promise<void>((res) => {
      resolveFinished = res;
    });

    Object.defineProperty(document, "startViewTransition", {
      configurable: true,
      writable: true,
      value: (cb: () => void) => {
        cb();
        attrInsideCallback = document.documentElement.getAttribute("data-theme-switching");
        return {
          ready: Promise.resolve(),
          updateCallbackDone: Promise.resolve(),
          finished,
          skipTransition() {},
        };
      },
    });

    setTheme("dark", { x: 120, y: 80 });

    expect(attrInsideCallback).toBe("true");
    expect(document.documentElement.classList.contains("dark")).toBe(true);

    resolveFinished();
    await Promise.resolve();
    await Promise.resolve();

    expect(document.documentElement.getAttribute("data-theme-switching")).toBeNull();
  });

  it("sets html[data-theme-switching] and clears it on next frame when ViewTransition is unavailable", () => {
    document.documentElement.classList.add("theme-light");
    document.documentElement.dataset.theme = "light";

    Object.defineProperty(document, "startViewTransition", {
      configurable: true,
      writable: true,
      value: undefined,
    });

    const scheduled: FrameRequestCallback[] = [];
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => {
      scheduled.push(cb);
      return scheduled.length;
    });

    setTheme("dark", { x: 20, y: 20 });

    expect(document.documentElement.getAttribute("data-theme-switching")).toBe("true");
    expect(document.documentElement.classList.contains("dark")).toBe(true);

    expect(scheduled.length).toBeGreaterThan(0);
    scheduled[0]?.(16);
    expect(document.documentElement.getAttribute("data-theme-switching")).toBeNull();
  });

  it("pauses CSS transitions under html[data-theme-switching='true'] and caps view-transition duration", () => {
    const liquidCss = fs.readFileSync(path.join(WEB_ROOT, "app", "liquid-controls.css"), "utf8");
    const globalsCss = fs.readFileSync(path.join(WEB_ROOT, "app", "globals.css"), "utf8");

    expect(liquidCss).toContain('html[data-theme-switching="true"]');
    expect(liquidCss).toContain("transition-property: none !important");
    expect(globalsCss).toMatch(/\.animate-fade-in[\s\S]*prefers-reduced-motion:\s*reduce/);
  });

  it("removes hardcoded light hex colors from FsrsMemoryBentoSection and uses semantic foregrounds in TodayReviewTab", () => {
    const bentoSrc = fs.readFileSync(
      path.join(WEB_ROOT, "features", "review", "components", "FsrsMemoryBentoSection.tsx"),
      "utf8",
    );
    const todaySrc = fs.readFileSync(
      path.join(WEB_ROOT, "features", "review", "components", "TodayReviewTab.tsx"),
      "utf8",
    );

    expect(bentoSrc).not.toMatch(/#(?:6e665d|9a5700|a84b18|1e6f43)\b/i);
    expect(todaySrc).toContain("text-[var(--warning-foreground)]");
    expect(todaySrc).toContain("text-[var(--info-foreground)]");
  });

  it("removes unused 4.92 MiB LongCang-Regular.ttf while keeping OFL license and server pdf.worker suppression", () => {
    expect(fs.existsSync(path.join(WEB_ROOT, "public", "fonts", "LongCang-Regular.ttf"))).toBe(
      false,
    );
    expect(fs.existsSync(path.join(WEB_ROOT, "public", "fonts", "LongCang-OFL.txt"))).toBe(true);

    const growthCss = fs.readFileSync(path.join(WEB_ROOT, "app", "growth-surfaces.css"), "utf8");
    expect(growthCss).not.toContain("LongCang-Regular.ttf");

    const nextConfig = fs.readFileSync(path.join(WEB_ROOT, "next.config.js"), "utf8");
    expect(nextConfig).toContain("pdf\\.worker\\.min\\.mjs");
    expect(nextConfig).toContain("emit: false");
  });

  it("fixes Wave 0 typos, internal feedback branch leaks, and adds composer pet clearance", () => {
    const zhApp = fs.readFileSync(path.join(WEB_ROOT, "locales", "zh", "app.json"), "utf8");
    const headerSrc = fs.readFileSync(
      path.join(WEB_ROOT, "components", "layout", "StudioWorkspaceHeader.tsx"),
      "utf8",
    );
    const composerSrc = fs.readFileSync(
      path.join(WEB_ROOT, "components", "chat", "home", "ChatComposer.tsx"),
      "utf8",
    );
    const proxySrc = fs.readFileSync(path.join(WEB_ROOT, "proxy.ts"), "utf8");

    expect(zhApp).not.toContain("进加入复习");
    expect(zhApp).not.toContain("feedback 分支");
    expect(headerSrc).not.toContain("feedback 分支");
    expect(composerSrc).toContain("data-composer-pet-clearance");
    expect(proxySrc).toContain('"/learning/study"');
  });

  it("styles LearningBackupSection native controls and folds CLI drill inside advanced troubleshooting", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify({ profiles: [], backups: [], active_profile: "default" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );
    render(<LearningBackupSection />);

    const selectEl = screen.getByTestId("backup-profile-select");
    expect(selectEl.className).toContain("rounded-lg");
    expect(selectEl.className).toContain("border");

    const detailsEl = screen.getByTestId(
      "backup-advanced-troubleshooting",
    ) as HTMLDetailsElement;
    expect(detailsEl.open).toBe(false);
    vi.unstubAllGlobals();
  });
});
