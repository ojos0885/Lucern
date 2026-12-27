import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { READER_ASK_EVENT } from "@/components/reading/reading-actions-context";
import { useReadingAskActions } from "@/components/reading/workspace/useReadingAskActions";
import { getReadingTurnState, resetReadingTurnState } from "@/lib/reading-turn-state";

const tour = vi.hoisted(() => vi.fn());
vi.mock("@/components/reading/workspace/sample-demo-events", () => ({
  publishSampleDemoAsk: tour,
}));

afterEach(() => {
  cleanup();
  resetReadingTurnState();
  vi.clearAllMocks();
});

function setup({ configured = true, sample = false, busy = false } = {}) {
  const sendMessage = vi.fn(() => getReadingTurnState());
  const requestModel = vi.fn(() => !configured);
  const setSelection = vi.fn();
  renderHook(() => useReadingAskActions({
    getActiveLocator: () => 2,
    linkedSessionIds: [],
    isStreaming: busy,
    sendMessage,
    requestModel,
    toggleCompanion: vi.fn(),
    prefillInputRef: { current: null },
    setSelection,
    sampleDemoActive: sample && !configured,
    quizLabel: "Quiz",
  }));
  return { sendMessage, requestModel, setSelection };
}

function ask(overrides: Record<string, unknown> = {}) {
  const event = new CustomEvent(READER_ASK_EVENT, {
    cancelable: true,
    detail: { locator: 4, quote: "f(x) = x²", prompt: "Show me where to start", breakdown: true, ...overrides },
  });
  act(() => { window.dispatchEvent(event); });
  return event;
}

describe("breakdown requests in the reader", () => {
  it("uses the selected exercise and its page at send time", () => {
    const { sendMessage } = setup();
    expect(ask().defaultPrevented).toBe(false);
    expect(sendMessage).toHaveBeenCalledOnce();
    expect(sendMessage.mock.results[0].value).toMatchObject({ locator: 4, selection: "f(x) = x²" });
    expect(tour).not.toHaveBeenCalled();
  });

  it.each([
    [{ unit: "page" }, "selection"],
    [{ attachments: [{ type: "image" }] }, "selection"],
    [{ unit: "page", wholeUnit: true }, "unit"],
  ])("restricts one-click breakdowns to the supplied page and selection", (detail, scope) => {
    const { sendMessage } = setup();
    ask(detail);
    expect(sendMessage).toHaveBeenCalledWith(
      expect.any(String),
      "attachments" in detail ? detail.attachments : undefined,
      {
        auto_reading_action: true,
        reading_breakdown: scope,
        search_scope: { scope: "section", page_from: 4, page_to: 4 },
      },
      undefined,
      expect.anything(),
      undefined,
    );
  });

  it.each([false, true])("retains a snip and opens setup without a canned reply (sample %s)", (sample) => {
    const { sendMessage, requestModel, setSelection } = setup({ configured: false, sample });
    expect(ask({ attachments: [{ type: "image" }] }).defaultPrevented).toBe(true);
    expect(requestModel).toHaveBeenCalledOnce();
    expect(sendMessage).not.toHaveBeenCalled();
    expect(setSelection).not.toHaveBeenCalled();
    expect(tour).not.toHaveBeenCalled();
  });

  it("keeps a selected passage while connecting and leaves ordinary tour prompts intact", () => {
    const { setSelection } = setup({ configured: false, sample: true });
    ask();
    expect(setSelection).toHaveBeenCalledWith({ quote: "f(x) = x²", locator: 4 });
    expect(tour).not.toHaveBeenCalled();
    ask({ breakdown: false });
    expect(tour).toHaveBeenCalledOnce();
  });

  it("does not dismiss the selection or enqueue a second answer during a turn", () => {
    const { sendMessage, requestModel } = setup({ busy: true });
    expect(ask().defaultPrevented).toBe(true);
    expect(sendMessage).not.toHaveBeenCalled();
    expect(requestModel).not.toHaveBeenCalled();
    expect(tour).not.toHaveBeenCalled();
  });
});
