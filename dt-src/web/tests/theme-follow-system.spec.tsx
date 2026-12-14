import { readFileSync } from "node:fs";
import path from "node:path";

import { render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { themeChoices } from "@/features/settings/theme-choices";
import ThemeScript from "@/components/ThemeScript";
import { THEME_STORAGE_KEY, initializeTheme, setTheme } from "@/lib/theme";

type SchemeListener = (event: { matches: boolean; media: string }) => void;

function installColorScheme(initialDark: boolean) {
  let dark = initialDark;
  const listeners = new Set<SchemeListener>();
  const query = "(prefers-color-scheme: dark)";
  const media = {
    get matches() {
      return dark;
    },
    media: query,
    onchange: null as ((event: { matches: boolean; media: string }) => void) | null,
    addListener(listener: SchemeListener) {
      listeners.add(listener);
    },
    removeListener(listener: SchemeListener) {
      listeners.delete(listener);
    },
    addEventListener(_type: string, listener: SchemeListener) {
      listeners.add(listener);
    },
    removeEventListener(_type: string, listener: SchemeListener) {
      listeners.delete(listener);
    },
    dispatchEvent() {
      return false;
    },
    listenerCount() {
      return listeners.size;
    },
    setDark(next: boolean) {
      dark = next;
      const event = { matches: next, media: query };
      for (const listener of [...listeners]) listener(event);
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
            dispatchEvent() {
              return false;
            },
          },
  });

  return media;
}

function runThemeScript() {
  const view = render(<ThemeScript />);
  const code = view.container.querySelector("script")?.textContent ?? "";
  expect(code).not.toBe("");
  new Function(code)();
  view.unmount();
}

afterEach(() => {
  localStorage.clear();
  document.documentElement.className = "";
});

describe("system theme follows the OS", () => {
  it("defaults first-visit to light without persisting and keeps light when OS changes", () => {
    const media = installColorScheme(true);

    expect(initializeTheme()).toBe("light");
    expect(document.documentElement.classList.contains("theme-light")).toBe(true);
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBeNull();

    media.setDark(true);

    expect(document.documentElement.classList.contains("theme-light")).toBe(true);
    expect(document.documentElement.classList.contains("dark")).toBe(false);
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBeNull();
  });

  it("keeps an explicit theme when the OS scheme changes", () => {
    const media = installColorScheme(true);

    // Subscribe via explicit system choice, then pick a palette to prove detach.
    setTheme("system");
    expect(media.listenerCount()).toBe(1);
    setTheme("light");
    expect(media.listenerCount()).toBe(0);

    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");
    expect(document.documentElement.classList.contains("theme-light")).toBe(true);

    media.setDark(false);

    expect(document.documentElement.classList.contains("theme-light")).toBe(true);
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");
  });

  it("stores an explicit system choice without freezing the resolved palette", () => {
    const media = installColorScheme(true);

    setTheme("system");

    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("system");
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(document.documentElement.classList.contains("theme-light")).toBe(false);

    media.setDark(false);

    expect(document.documentElement.classList.contains("theme-light")).toBe(true);
    expect(document.documentElement.classList.contains("dark")).toBe(false);
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("system");
  });

  it("reloads a stored system preference without rewriting the resolved palette", () => {
    const media = installColorScheme(false);
    localStorage.setItem(THEME_STORAGE_KEY, "system");

    expect(initializeTheme()).toBe("light");
    expect(document.documentElement.classList.contains("theme-light")).toBe(true);
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("system");

    media.setDark(true);

    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("system");
  });
});

describe("theme script before hydration", () => {
  it("paints light by default on fresh visit without writing into localStorage", () => {
    installColorScheme(true);

    runThemeScript();

    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBeNull();
    expect(document.documentElement.classList.contains("theme-light")).toBe(true);
    expect(document.documentElement.classList.contains("dark")).toBe(false);
    expect(document.documentElement.lang).toBe("zh-CN");
  });

  it("paints a stored system preference from the OS without overwriting it", () => {
    installColorScheme(false);
    localStorage.setItem(THEME_STORAGE_KEY, "system");

    runThemeScript();

    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("system");
    expect(document.documentElement.classList.contains("theme-light")).toBe(true);
    expect(document.documentElement.classList.contains("dark")).toBe(false);
  });

  it("still paints an explicit stored theme", () => {
    installColorScheme(true);
    localStorage.setItem(THEME_STORAGE_KEY, "glass");

    runThemeScript();

    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");
    expect(document.documentElement.classList.contains("theme-light")).toBe(true);
    expect(document.documentElement.classList.contains("dark")).toBe(false);
  });
});

describe("appearance settings", () => {
  it("offers a System option alongside the explicit themes", () => {
    const source = readFileSync(
      path.join(process.cwd(), "features", "settings", "sections", "AppearanceSettingsSection.tsx"),
      "utf8",
    );

    expect(themeChoices).toEqual([
      { value: "system", label: "System" },
      { value: "light", label: "Warm Paper" },
      { value: "dark", label: "Dark" },
    ]);
    expect(source).toContain("themeChoices.map(");
    expect(source).toContain("label={t(label)}");
  });

  it("starts the live system listener from the app shell", () => {
    const source = readFileSync(path.join(process.cwd(), "context", "AppShellContext.tsx"), "utf8");

    expect(source).toMatch(/initializeTheme\s*\(/);
  });
});
