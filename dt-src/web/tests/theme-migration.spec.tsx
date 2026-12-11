import React, { useRef } from "react";
import { render, screen } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import ThemeScript from "@/components/ThemeScript";
import {
  applyThemeToDocument,
  getStoredTheme,
  initializeTheme,
  setTheme,
  THEME_STORAGE_KEY,
} from "@/lib/theme";
import { useResolvedDark } from "@/vendor/thinking-orbs/theme";

afterEach(() => {
  vi.restoreAllMocks();
  document.documentElement.removeAttribute("data-theme");
  document.documentElement.removeAttribute("data-theme-mode");
});

beforeEach(() => {
  localStorage.removeItem(THEME_STORAGE_KEY);
  document.documentElement.className = "";
});

it.each(["dark", "light"] as const)("persists the chosen %s palette", (theme) => {
  document.documentElement.className = "theme-glass theme-snow";
  setTheme(theme);
  expect(getStoredTheme()).toBe(theme);
  expect(initializeTheme()).toBe(theme);
  expect(document.documentElement.className).toBe(theme === "dark" ? "dark" : "theme-light");
  expect(document.documentElement.dataset.themeMode).toBe(theme);
});

it.each(["glass", "snow", "study", "glacier", "gemini"])(
  "migrates the saved %s palette before and after hydration",
  (legacy) => {
    localStorage.setItem(THEME_STORAGE_KEY, legacy);
    localStorage.setItem("deeptutor-language", "zh");
    document.documentElement.className = "dark theme-glass theme-snow";
    const markup = renderToStaticMarkup(<ThemeScript />);
    const code = markup.match(/<script[^>]*>([\s\S]*?)<\/script>/)?.[1];
    expect(code).toBeTruthy();
    new Function("window", "document", "localStorage", code!)(window, document, localStorage);
    expect(document.documentElement.className).toBe("theme-light");
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(localStorage.getItem("deeptutor-language")).toBe("zh");
    localStorage.setItem(THEME_STORAGE_KEY, legacy);
    expect(initializeTheme()).toBe("light");
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");
  },
);

it("resolves thinking-orbs substrate to light when app uses a light palette under dark OS", () => {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    value: () => ({
      matches: true,
      media: "(prefers-color-scheme: dark)",
      addEventListener() {},
      removeEventListener() {},
    }),
  });

  function Probe() {
    const ref = useRef<HTMLDivElement>(null);
    const dark = useResolvedDark("auto", ref);
    return <div ref={ref}>{dark ? "dark" : "light"}</div>;
  }

  for (const theme of ["light"] as const) {
    applyThemeToDocument(theme);
    const view = render(<Probe />);
    expect(screen.getByText("light")).toBeInTheDocument();
    view.unmount();
  }

  applyThemeToDocument("dark");
  const view = render(<Probe />);
  expect(screen.getByText("dark")).toBeInTheDocument();
  view.unmount();
});
