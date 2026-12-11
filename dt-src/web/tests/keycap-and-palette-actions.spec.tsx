import React from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flashKeycapEcho } from "@/lib/keycap-echo";
import { setKeycapEchoEnabled } from "@/lib/feedback-experience";
import { CommandPalette } from "@/components/sidebar/CommandPalette";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/learning",
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts?.name ? `${key}:${String(opts.name)}` : key,
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/features/capabilities/useCapabilityCatalog", () => ({
  useCapabilityFilter: () => () => true,
}));

vi.mock("@/hooks/useLearningIndex", () => ({
  useLearningIndex: () => ({
    sources: { books: [], mastery: [], reading: [], watching: [], practice: [] },
  }),
}));


Element.prototype.scrollIntoView = vi.fn();

describe("keycap depression echo & CommandPalette sensory quick actions", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    localStorage.clear();
    sessionStorage.clear();
    setKeycapEchoEnabled(true);
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("flashes data-key-pressed on target controls for 95ms and respects keycapEchoEnabled toggle", () => {
    const btn = document.createElement("button");
    btn.setAttribute("data-practice-choice-idx", "1");
    document.body.appendChild(btn);

    try {
      expect(flashKeycapEcho('[data-practice-choice-idx="1"]')).toBe(true);
      expect(btn.getAttribute("data-key-pressed")).toBe("true");

      vi.advanceTimersByTime(100);
      expect(btn.getAttribute("data-key-pressed")).toBeNull();

      setKeycapEchoEnabled(false);
      expect(flashKeycapEcho(btn)).toBe(false);
      expect(btn.getAttribute("data-key-pressed")).toBeNull();
    } finally {
      btn.remove();
    }
  });

  it("prunes legacy focus-ritual and SFX gimmicks from Ctrl+K CommandPalette while keeping core jumps", () => {
    const onClose = vi.fn();
    render(
      <CommandPalette
        open
        onClose={onClose}
        allowedSurfaces={null}
        sessions={[]}
        onNewChat={vi.fn()}
      />,
    );

    const input = screen.getByRole("combobox");
    fireEvent.change(input, { target: { value: "番茄钟" } });
    expect(screen.queryByTestId("command-palette-item-studio-toggle-focus-ritual")).toBeNull();

    fireEvent.change(input, { target: { value: "静音" } });
    expect(screen.queryByTestId("command-palette-item-studio-toggle-sfx")).toBeNull();

    fireEvent.change(input, { target: { value: "studio.cmd.openPractice" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
