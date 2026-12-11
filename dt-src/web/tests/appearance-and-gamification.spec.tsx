import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { QuickAppearancePopover } from "@/components/layout/StudioHeaderPopovers";
import { StepAuditChallengeCard } from "@/components/learning/practice/StepAuditChallenge";
import { initI18n } from "@/i18n/init";
import { apiFetch } from "@/lib/api";
import * as practiceApi from "@/lib/practice-api";
import { chooseQuickTheme, hasPendingQuickThemeSave } from "@/lib/quick-theme-preference";
import {
  applyThemeToDocument,
  initializeTheme,
  normalizeThemePreference,
  setTheme,
  THEME_STORAGE_KEY,
} from "@/lib/theme";

vi.mock("@/lib/api", () => ({
  apiFetch: vi.fn(() => Promise.resolve({ ok: true })),
  apiUrl: (path: string) => path,
}));

vi.mock("@/context/AppShellContext", () => ({
  useAppShell: () => ({
    theme: "light",
    setTheme: vi.fn(),
  }),
}));

vi.mock("@/lib/practice-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/practice-api")>();
  return {
    ...actual,
    getPracticeStepAudit: vi.fn(),
    getPracticeAlchemySandbox: vi.fn(),
  };
});

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  document.documentElement.className = "";
  document.documentElement.removeAttribute("data-desktop-shell");
  initI18n("en");
});

afterEach(() => {
  document.documentElement.removeAttribute("data-theme");
  document.documentElement.removeAttribute("data-theme-mode");
  document.documentElement.removeAttribute("data-desktop-shell");
  Reflect.deleteProperty(document, "startViewTransition");
});

describe("Warm Paper theme, quick popover switching & interactive gamification", () => {
  it("migrates retired study/light/snow themes to light and applies theme-light class when light is selected", () => {
    expect(normalizeThemePreference("study")).toBe("light");
    expect(normalizeThemePreference("light")).toBe("light");
    expect(normalizeThemePreference("snow")).toBe("light");
    localStorage.setItem(THEME_STORAGE_KEY, "study");
    expect(initializeTheme()).toBe("light");
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");

    setTheme("light");
    expect(document.documentElement.classList.contains("theme-light")).toBe(true);
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");

    applyThemeToDocument("light");
    expect(document.documentElement.getAttribute("data-theme-mode")).toBe("light");
  });

  it("switches themes reliably from QuickAppearancePopover, persists to backend, and displays Warm Paper", () => {
    localStorage.setItem(THEME_STORAGE_KEY, "light");
    applyThemeToDocument("light");
    document.documentElement.setAttribute("data-desktop-shell", "true");

    const onClose = vi.fn();
    render(<QuickAppearancePopover onClose={onClose} />);

    expect(screen.getByRole("menuitemradio", { name: "Warm Paper" })).toHaveAttribute("aria-checked", "true");
    expect(screen.queryByRole("menuitemradio", { name: /Gemini/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("menuitemradio", { name: "Default" })).not.toBeInTheDocument();
    expect(screen.queryByRole("menuitemradio", { name: "Cream" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("menuitemradio", { name: "Dark" }));

    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(document.documentElement.classList.contains("theme-light")).toBe(false);
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(vi.mocked(apiFetch)).toHaveBeenCalledWith(
      "/api/settings/ui",
      expect.objectContaining({
        method: "PUT",
        body: JSON.stringify({ theme: "dark" }),
      }),
    );
  });

  it("applies theme deterministically even when startViewTransition skips or aborts", async () => {
    applyThemeToDocument("dark");
    Object.defineProperty(document, "startViewTransition", {
      configurable: true,
      writable: true,
      value: vi.fn(() => ({
        ready: Promise.reject(new Error("aborted")),
        updateCallbackDone: Promise.reject(new Error("aborted")),
        finished: Promise.reject(new Error("aborted")),
        skipTransition: vi.fn(),
        types: new Set<string>(),
      })),
    });

    setTheme("light", { x: 200, y: 80 });
    await Promise.resolve();
    await Promise.resolve();

    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(document.documentElement.classList.contains("theme-light")).toBe(true);
    expect(document.documentElement.classList.contains("dark")).toBe(false);
    expect(document.documentElement.style.getPropertyValue("--dt-theme-anim")).toBe("");
  });

  it("keeps the latest theme when older animations or settings writes finish late", async () => {
    const animations: Array<() => void> = [];
    Object.defineProperty(document, "startViewTransition", {
      configurable: true,
      value: (update: () => void) => {
        animations.push(update);
        return { finished: Promise.resolve() };
      },
    });
    let finishFirstWrite!: (response: Response) => void;
    vi.mocked(apiFetch).mockReturnValueOnce(new Promise(resolve => { finishFirstWrite = resolve; }));

    applyThemeToDocument("light");
    chooseQuickTheme("dark");
    chooseQuickTheme("light");
    expect(vi.mocked(apiFetch)).toHaveBeenCalledTimes(1);
    // Returning to the currently painted palette cancels the pending dark reveal.
    expect(animations).toHaveLength(1);
    animations[0]();
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");

    finishFirstWrite(new Response(null, { status: 204 }));
    await waitFor(() => expect(hasPendingQuickThemeSave()).toBe(false));
    expect(vi.mocked(apiFetch)).toHaveBeenNthCalledWith(
      2,
      "/api/settings/ui",
      expect.objectContaining({ body: JSON.stringify({ theme: "light" }) }),
    );
  });

  it("evaluates Step Audit stamps accurately and emits exploration bonus", async () => {
    vi.mocked(practiceApi.getPracticeStepAudit).mockResolvedValue({
      entry_id: 11,
      title: "Step Auditor",
      prompt: "Check denominator boundary",
      steps: ["Check domain x != -1", "Cross multiply cleanly"],
      claim: "Boundary holds for all real x",
      expected_verdict: "red",
      rationale: "At x = -1 the denominator vanishes.",
    });

    const onSolved = vi.fn();
    render(<StepAuditChallengeCard entryId={11} onSolved={onSolved} />);

    fireEvent.click(screen.getByRole("button", { name: "Step audit check" }));
    await screen.findByTestId("step-audit-card");

    fireEvent.click(screen.getByRole("button", { name: /Check domain x != -1/ }));
    expect(screen.getByText("Steps checked 1/2")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Stamp sound" }));
    expect(
      screen.getByText("Not quite — compare the highlight claim against the conditions above."),
    ).toBeInTheDocument();
    expect(onSolved).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Stamp gap" }));
    expect(screen.getByText("Accurate audit! +15 exploration momentum")).toBeInTheDocument();
    expect(onSolved).toHaveBeenCalledWith({
      key: "step_audit:11",
      bonus: 15,
      label: "Step audit cleared",
    });
  });
});
