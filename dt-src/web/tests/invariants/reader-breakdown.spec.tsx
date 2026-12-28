import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { QuestionBreakdownBar } from "@/components/reading/QuestionBreakdownBar";
import { unitLabel } from "@/lib/reading-unit-label";
import zh from "@/locales/zh/app.json";
import en from "@/locales/en/app.json";
import { READER_ASK_EVENT } from "@/components/reading/reading-actions-context";

const text = vi.hoisted(() => vi.fn());
vi.mock("@/lib/reading-api", () => ({ getUnitText: text }));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

const ask = vi.fn();
const props = {
  materialId: "calculus", locator: 3, unit: "page", snipping: false, onToggleSnip: vi.fn(),
  onClose: vi.fn(), streaming: false,
};
beforeEach(() => {
  vi.resetAllMocks();
  window.addEventListener(READER_ASK_EVENT, ask);
});
afterEach(() => {
  window.removeEventListener(READER_ASK_EVENT, ask);
  cleanup();
});

describe("breakdown in a reading workspace", () => {
  it("waits for an explicit choice, sends this page once, and keeps the snip tool local", async () => {
    text.mockResolvedValue({ text: "Find the limit of f(x).", locator: 3 });
    render(<QuestionBreakdownBar {...props} />);
    expect(text).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("breakdown-snip"));
    expect(props.onToggleSnip).toHaveBeenCalledOnce();
    expect(ask).not.toHaveBeenCalled();
    const page = screen.getByTestId("breakdown-unit");
    fireEvent.click(page);
    fireEvent.click(page);
    await waitFor(() => expect(ask).toHaveBeenCalledOnce());
    expect(text).toHaveBeenCalledExactlyOnceWith("calculus", 3, expect.any(AbortSignal));
    expect(ask.mock.calls[0][0].detail).toMatchObject({
      locator: 3, quote: "Find the limit of f(x).", prompt: "problemBreakdown.pagePrompt", breakdown: true,
    });
  });

  it.each([
    ["page", "页", "Page"],
    ["slide", "张", "Slide"],
    ["chapter", "章", "Chapter"],
    ["section", "节", "Section"],
    ["segment", "段", "Segment"],
  ] as const)("keeps a numeric %s locator readable in both languages", (unit, zhCounter, enCounter) => {
    const key = unitLabel(unit);
    for (const [messages, counter] of [[zh, zhCounter], [en, enCounter]] as const) {
      const table: Record<string, string> = messages;
      expect(table[key]).toBe(counter);
      if (unit === "segment") continue;
      expect(table["problemBreakdown." + unit]).toBeTruthy();
      const prompt = table["problemBreakdown." + unit + "Prompt"];
      expect(prompt).toBeTruthy();
      if (unit === "slide" || unit === "page") expect(prompt).toContain("{{page}}");
    }
  });

  it.each(["slide", "chapter", "section"] as const)("uses the current %s for both the action and its message", async (unit) => {
    text.mockResolvedValueOnce({ text: "Exercise 3", locator: 3, unit });
    render(<QuestionBreakdownBar {...props} unit={unit} />);
    expect(screen.queryByTestId("breakdown-snip")).toBeNull();
    const action = screen.getByTestId("breakdown-unit");
    expect(action).toHaveTextContent("problemBreakdown." + unit);
    fireEvent.click(action);
    await waitFor(() => expect(ask).toHaveBeenCalledOnce());
    expect(ask.mock.calls[0][0].detail).toMatchObject({
      unit, locator: 3, quote: "Exercise 3", wholeUnit: true,
      prompt: "problemBreakdown." + unit + "Prompt",
    });
  });

  it("does not send a late page after a material switch or if the page is blank", async () => {
    let resolve!: (x: unknown) => void;
    text.mockReturnValueOnce(new Promise(done => { resolve = done; }));
    const { rerender } = render(<QuestionBreakdownBar {...props} />);
    fireEvent.click(screen.getByTestId("breakdown-unit"));
    rerender(<QuestionBreakdownBar {...props} materialId="geometry" locator={1} />);
    await act(async () => resolve({ text: "from old document", locator: 3 }));
    expect(ask).not.toHaveBeenCalled();
    text.mockResolvedValueOnce({ text: " ", locator: 1 });
    fireEvent.click(screen.getByTestId("breakdown-unit"));
    await screen.findByText("problemBreakdown.empty");
    expect(ask).not.toHaveBeenCalled();
    expect(screen.getByTestId("breakdown-snip")).toBeEnabled();
  });

  it("keeps a failed read retryable, skips snipping for text and respects ongoing turns", async () => {
    const { rerender } = render(<QuestionBreakdownBar {...props} unit="section" streaming />);
    expect(screen.getByTestId("breakdown-unit")).toBeDisabled();
    expect(screen.queryByTestId("breakdown-snip")).toBeNull();
    rerender(<QuestionBreakdownBar {...props} unit="section" />);
    text.mockRejectedValueOnce(new Error("offline"));
    fireEvent.click(screen.getByTestId("breakdown-unit"));
    await screen.findByText("problemBreakdown.readFailed");
    expect(ask).not.toHaveBeenCalled();
    text.mockResolvedValueOnce({ text: "Exercise 7", locator: 3 });
    fireEvent.click(screen.getByTestId("breakdown-unit"));
    await waitFor(() => expect(ask).toHaveBeenCalledOnce());
    expect(ask.mock.calls[0][0].detail.prompt).toBe("problemBreakdown.sectionPrompt");
  });
});
