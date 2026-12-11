import fs from "node:fs";
import path from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { applyFocusMode, FOCUS_STYLE_ID } from "../../apps/desktop/src/learning-focus-css.mjs";

afterEach(() => {
  document.getElementById(FOCUS_STYLE_ID)?.remove();
  document.documentElement.removeAttribute("data-lucern-focus-mode");
  document.documentElement.removeAttribute("data-tarn-focus-mode");
  document.body.innerHTML = "";
  delete (window as unknown as Record<string, unknown>).__lucernFocusMode;
});

describe("Phase 5 Gates & Pure CSS Focus Mode Verification", () => {
  it("V06: toggles pure CSS focus mode without censoring any video titles or topics", () => {
    const host = document.createElement("div");
    host.innerHTML = `
      <ytd-rich-item-renderer id="card-pol-course"><h3><a>政治学导论与公考行测备考第3讲</a></h3></ytd-rich-item-renderer>
      <ytd-rich-item-renderer id="card-pol-en"><h3><a>Political Science 101 Lecture 1</a></h3></ytd-rich-item-renderer>
      <div id="comments">Comments</div>
    `;
    document.body.appendChild(host);

    const on = applyFocusMode({ focusMode: true, reveal: false, hostname: "www.youtube.com" });
    expect(on).toEqual({ focusMode: true });
    expect(document.documentElement.getAttribute("data-lucern-focus-mode")).toBe("on");
    const style = document.getElementById(FOCUS_STYLE_ID);
    expect(style).not.toBeNull();
    expect(style?.textContent).toContain("#comments");
    // Bilibili bucket is cleanly isolated from YouTube host
    expect(style?.textContent).not.toContain(".recommend-list-v1");
    // Zero per-card topic censorship attributes applied to any video item.
    expect(document.getElementById("card-pol-course")?.hasAttribute("data-deeptutor-topic-hidden")).toBe(false);
    expect(document.getElementById("card-pol-en")?.hasAttribute("data-deeptutor-topic-hidden")).toBe(false);

    // Turning focus mode off (or temporary reveal) removes the stylesheet cleanly.
    const off = applyFocusMode({ focusMode: true, reveal: true, hostname: "www.youtube.com" });
    expect(off).toEqual({ focusMode: false });
    expect(document.getElementById(FOCUS_STYLE_ID)).toBeNull();
    expect(document.documentElement.hasAttribute("data-lucern-focus-mode")).toBe(false);
  });

  it("registers Studio and keyboard checks in the shared Playwright projects and ships accessible styling", () => {
    const webRoot = process.cwd();
    const pkg = JSON.parse(fs.readFileSync(path.join(webRoot, "package.json"), "utf8"));
    expect(pkg.scripts["test:studio:phase5"]).toBeTruthy();
    expect(pkg.scripts["test:studio:phase5"]).toContain("--project=ui-matrix-nightly");
    const config = fs.readFileSync(path.join(webRoot, "playwright.config.ts"), "utf8");
    expect(config).toContain("smoke-chromium");
    expect(config).toContain("ui-keyboard.audit.ts");
    expect(config).toContain("ui-matrix-nightly");
    expect(
      fs.existsSync(path.join(webRoot, "tests/e2e/studio-phase5-regression.audit.ts")),
    ).toBe(true);

    const globalsCss = fs.readFileSync(path.join(webRoot, "app/globals.css"), "utf8");
    const studyCss = fs.readFileSync(path.join(webRoot, "app/study.css"), "utf8");
    const budgetsJs = fs.readFileSync(path.join(webRoot, "scripts/route_budgets.mjs"), "utf8");
    expect(globalsCss).toContain("prefers-reduced-motion");
    expect(globalsCss).toContain("pointer: coarse");
    expect(studyCss).toMatch(/@media\s*\(forced-colors:\s*active\)[\s\S]*?:focus-visible\s*\{\s*outline-color:\s*Highlight;/);
    expect(budgetsJs).toContain("ROOT_SHELL_BUDGET_KB = 390");
  });
});
