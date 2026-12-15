import { act, fireEvent, render, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as clipboard from "@/lib/clipboard";
import RichCodeBlock from "@/components/common/RichCodeBlock";
import {
  getCodeBlockTheme,
  getCodeBlockThemeBackground,
} from "@/components/common/code-block-themes";
import { AppShellProvider } from "@/context/AppShellContext";
import {
  CODE_BLOCK_SHOW_LINE_NUMBERS_STORAGE_KEY,
  CODE_BLOCK_THEME_STORAGE_KEY,
  CODE_BLOCK_WRAP_LONG_LINES_STORAGE_KEY,
  LANGUAGE_STORAGE_KEY,
} from "@/context/app-shell-storage";

function setCodeBlockPreferences({
  theme,
  showLineNumbers,
  wrapLongLines,
}: {
  theme: string;
  showLineNumbers: boolean;
  wrapLongLines: boolean;
}) {
  localStorage.setItem(CODE_BLOCK_THEME_STORAGE_KEY, theme);
  localStorage.setItem(
    CODE_BLOCK_SHOW_LINE_NUMBERS_STORAGE_KEY,
    String(showLineNumbers),
  );
  localStorage.setItem(
    CODE_BLOCK_WRAP_LONG_LINES_STORAGE_KEY,
    String(wrapLongLines),
  );
}

function renderCodeBlock(raw: string, lang: string) {
  return render(
    <AppShellProvider>
      <RichCodeBlock raw={raw} lang={lang} />
    </AppShellProvider>,
  );
}

describe("RichCodeBlock preferences", () => {
  beforeEach(() => {
    localStorage.setItem(LANGUAGE_STORAGE_KEY, "en");
  });

  it("uses the selected theme background instead of a hardcoded dark style", async () => {
    setCodeBlockPreferences({
      theme: "oneLight",
      showLineNumbers: false,
      wrapLongLines: false,
    });
    const oneLightBackground = getCodeBlockThemeBackground(
      await getCodeBlockTheme("oneLight"),
    );

    const { container } = renderCodeBlock("const value = 1;", "js");
    expect(oneLightBackground).toBeTruthy();
    const colorProbe = document.createElement("div");
    colorProbe.style.backgroundColor = oneLightBackground!;
    await waitFor(() => {
      expect(
        (container.querySelector(".md-code-block") as HTMLElement | null)?.style
          .backgroundColor,
      ).toBe(colorProbe.style.backgroundColor);
    });
    expect(container.innerHTML).not.toMatch(/background:\s*#1f2937/);
  });

  it("copies the source verbatim for 1.6s and toggles wrapping for this block", async () => {
    setCodeBlockPreferences({ theme: "lucernAuto", wrapLongLines: false, showLineNumbers: true });
    const write = vi.spyOn(clipboard, "copyText").mockResolvedValue();
    const raw = "  const answer = 42;\n  answer;";
    const { container, getByRole } = renderCodeBlock(raw, "typescript");
    const toggle = getByRole("button", { name: "Wrap long lines" });
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-pressed", "true");
    expect(container.querySelector("pre")).toHaveStyle({ whiteSpace: "pre-wrap" });
    vi.useFakeTimers();
    try {
      await act(async () => fireEvent.click(getByRole("button", { name: "Copy code" })));
      expect(write).toHaveBeenCalledWith(raw);
      expect(getByRole("status")).toHaveTextContent("Copied");
      act(() => vi.advanceTimersByTime(1599));
      expect(getByRole("button", { name: "Copied" })).toBeVisible();
      act(() => vi.advanceTimersByTime(1));
      expect(getByRole("button", { name: "Copy code" })).toBeVisible();
    } finally {
      vi.useRealTimers();
    }
  });

  it("reports a rejected clipboard write truthfully", async () => {
    setCodeBlockPreferences({ theme: "lucernAuto", wrapLongLines: false, showLineNumbers: false });
    vi.spyOn(clipboard, "copyText").mockRejectedValue(new Error("denied"));
    const { getByRole } = renderCodeBlock("foo", "text");
    fireEvent.click(getByRole("button", { name: "Copy code" }));
    await waitFor(() => expect(getByRole("status")).toHaveTextContent("Could not copy"));
  });

  it("honors line-number and wrap preferences for highlighted blocks", async () => {
    setCodeBlockPreferences({
      theme: "dracula",
      showLineNumbers: true,
      wrapLongLines: true,
    });
    const { container } = renderCodeBlock(
      "print('hello')\nprint('world')",
      "python",
    );

    await waitFor(() => {
      expect(container.innerHTML).toMatch(
        /react-syntax-highlighter-line-number/,
      );
      expect(container.innerHTML).toMatch(
        /<pre[^>]*style="[^"]*white-space:\s*pre-wrap[^"]*"/,
      );
    });
  });

  it("honors line-number and wrap preferences for plain text", async () => {
    setCodeBlockPreferences({
      theme: "oneDark",
      showLineNumbers: true,
      wrapLongLines: true,
    });
    const { container } = renderCodeBlock(
      "plain text line\nanother line",
      "text",
    );

    await waitFor(() => {
      expect(container.innerHTML).toMatch(
        /react-syntax-highlighter-line-number/,
      );
      expect(container.innerHTML).toMatch(
        /<pre[^>]*style="[^"]*white-space:\s*pre-wrap[^"]*"/,
      );
    });
    expect(container.innerHTML).not.toMatch(/unknown language/i);
  });

  it("keeps long lines horizontally scrollable when wrapping is disabled", async () => {
    setCodeBlockPreferences({
      theme: "dracula",
      showLineNumbers: false,
      wrapLongLines: false,
    });
    const { container } = renderCodeBlock(
      "const veryLongLine = 'this should stay on one line and scroll instead of wrapping';",
      "javascript",
    );

    await waitFor(() => {
      expect(container.innerHTML).toMatch(
        /<pre[^>]*style="[^"]*overflow-x:\s*auto[^"]*"/,
      );
    });
    expect(container.innerHTML).not.toMatch(
      /<pre[^>]*style="[^"]*white-space:\s*pre-wrap[^"]*"/,
    );
  });

  it("breaks long unbroken tokens when wrapping is enabled", async () => {
    setCodeBlockPreferences({
      theme: "oneLight",
      showLineNumbers: false,
      wrapLongLines: true,
    });
    const { container } = renderCodeBlock("a".repeat(200), "javascript");

    await waitFor(() => {
      expect(container.innerHTML).toMatch(
        /<pre[^>]*style="[^"]*word-wrap:\s*break-word[^"]*"/,
      );
      expect(container.innerHTML).toMatch(
        /<code[^>]*style="[^"]*word-wrap:\s*break-word[^"]*"/,
      );
    });
  });

  it("does not let line-number flex wrappers defeat overflow wrapping", async () => {
    setCodeBlockPreferences({
      theme: "oneLight",
      showLineNumbers: true,
      wrapLongLines: true,
    });
    const { container } = renderCodeBlock(
      `${"a".repeat(200)} tail`,
      "javascript",
    );

    await waitFor(() => {
      expect(container.innerHTML).toMatch(
        /react-syntax-highlighter-line-number/,
      );
    });
    const code = container.querySelector("code");
    expect(code).not.toBeNull();
    expect(code!.innerHTML).not.toMatch(
      /<span[^>]*style="[^"]*display:\s*flex[^"]*"/,
    );
  });

  it("renders an unregistered language as readable plain code", async () => {
    setCodeBlockPreferences({
      theme: "oneDark",
      showLineNumbers: false,
      wrapLongLines: false,
    });
    const { container } = renderCodeBlock("++[>++<-]", "brainfuck");
    await waitFor(() => {
      expect(container.querySelector(".md-code-block")).not.toBeNull();
      expect(container.textContent).toContain("++[>++<-]");
    });
  });
});
