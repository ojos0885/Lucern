import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useChatAutoScroll } from "@/hooks/useChatAutoScroll";
import { useLayoutEffect } from "react";

let height: number;
let top: number;
let following: { current: boolean };
let frames: Map<number, FrameRequestCallback>;
let nextFrame: number;
let mutations: Array<() => void>;
let resizes: Array<() => void>;

function flushLayout() {
  act(() => {
    mutations.forEach(callback => callback());
    resizes.forEach(callback => callback());
    const pending = [...frames.values()];
    frames.clear();
    pending.forEach(callback => callback(performance.now()));
  });
}

function Harness({ streaming = true, completion = false, session = "s1", answer = true }: { streaming?: boolean; completion?: boolean; session?: string; answer?: boolean }) {
  const { containerRef, endRef, handleScroll, shouldAutoScrollRef, isScrolledAway, scrollToBottom } = useChatAutoScroll({
    hasMessages: true,
    isStreaming: streaming,
    composerHeight: 0,
    messageCount: 2,
    lastMessageContent: "Reply",
    focusCompletedAnswer: completion,
    completionSessionId: session,
    completionMessageId: "a1",
  });
  useLayoutEffect(() => { following = shouldAutoScrollRef; }, [shouldAutoScrollRef]);
  return <div data-testid="scroll" data-away={isScrolledAway ? "true" : "false"} onScroll={handleScroll} ref={containerRef}>
    <div><p>Question</p><div data-chat-message-id="a1"><p>Working</p>{answer && <div data-chat-final-answer><p data-chat-answer-text>Reply</p></div>}</div><button>Open working notes</button><button type="button" onClick={() => { shouldAutoScrollRef.current = true; scrollToBottom("instant"); }}>Follow</button><div ref={endRef} /></div>
  </div>;
}

beforeEach(() => {
  height = 1000; top = 0; nextFrame = 0;
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    return { top: this.hasAttribute("data-chat-answer-text") ? 400 - top : 0 } as DOMRect;
  });
  frames = new Map(); mutations = []; resizes = [];
  vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(200);
  vi.spyOn(Element.prototype, "scrollHeight", "get").mockImplementation(() => height);
  vi.spyOn(Element.prototype, "scrollTop", "get").mockImplementation(() => top);
  vi.spyOn(Element.prototype, "scrollTop", "set").mockImplementation(value => {
    top = Math.max(0, Math.min(value, height - 200));
  });
  vi.useFakeTimers();
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => {
    frames.set(++nextFrame, callback); return nextFrame;
  });
  vi.stubGlobal("cancelAnimationFrame", (id: number) => frames.delete(id));
  vi.stubGlobal("MutationObserver", class {
    callback: () => void;
    constructor(callback: () => void) { this.callback = callback; }
    observe() { mutations.push(this.callback); }
    disconnect() { mutations = mutations.filter(callback => callback !== this.callback); }
  });
  vi.stubGlobal("ResizeObserver", class {
    callback: () => void;
    constructor(callback: () => void) { this.callback = callback; }
    observe() { resizes.push(this.callback); }
    unobserve() {}
    disconnect() { resizes = resizes.filter(callback => callback !== this.callback); }
  });
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("lands on the final prose after completion and preserves that line through late layout", () => {
  const { rerender } = render(<Harness completion />); flushLayout();
  expect(top).toBe(800);
  rerender(<Harness completion streaming={false} />); flushLayout();
  expect(top).toBe(344);
  height = 1800; flushLayout();
  expect(top).toBe(344);
  fireEvent.wheel(screen.getByTestId("scroll"), { deltaY: 40 });
  top = 500; fireEvent.scroll(screen.getByTestId("scroll")); flushLayout();
  expect(top).toBe(500);
});

it("does not move a reader who already scrolled away before completion", () => {
  const { rerender } = render(<Harness completion />); flushLayout();
  top = 100; fireEvent.scroll(screen.getByTestId("scroll"));
  rerender(<Harness completion streaming={false} />); flushLayout();
  expect(top).toBe(100);
});

it.each(["history", "session", "card", "no answer"])("does not focus an answer for %s", (scenario) => {
  const { rerender } = render(<Harness completion streaming={scenario !== "history"} />); flushLayout();
  rerender(<Harness completion={scenario !== "card"} streaming={false} session={scenario === "session" ? "s2" : "s1"} answer={scenario !== "no answer"} />); flushLayout();
  expect(top).toBe(800);
});

it("re-arms the live end for the next message after reading the completed answer", () => {
  const { rerender } = render(<Harness completion />); flushLayout();
  rerender(<Harness completion streaming={false} />); flushLayout();
  fireEvent.click(screen.getByRole("button", { name: "Follow" }));
  rerender(<Harness completion />); height = 1800; flushLayout();
  expect(top).toBe(1600);
});

it("does not mistake automatic scroll clamping on a collapsing trace for user scrolling", () => {
  render(<Harness />); flushLayout();
  expect(top).toBe(800);
  // The browser clamps scrollTop when a disclosure makes the document shorter.
  height = 500; top = 300;
  fireEvent.scroll(screen.getByTestId("scroll")); flushLayout();
  expect(following.current).toBe(true);
  height = 1400; flushLayout();
  expect(top).toBe(1200);
});

it("keeps the latest messages in view when late content grows after stream settlement", () => {
  render(<Harness streaming={false} />); flushLayout();
  act(() => vi.advanceTimersByTime(15000));
  height = 1800; flushLayout();
  expect(top).toBe(1600);
});

it("does not pull a reader back down after an upward wheel gesture", () => {
  render(<Harness />); flushLayout();
  fireEvent.wheel(screen.getByTestId("scroll"), { deltaY: -20 });
  top = 400; fireEvent.scroll(screen.getByTestId("scroll"));
  height = 1800; flushLayout();
  expect(top).toBe(400);
  expect(following.current).toBe(false);
});

it("recognizes manual scrollbar movement without requiring a wheel gesture", () => {
  render(<Harness />); flushLayout();
  top = 400; fireEvent.scroll(screen.getByTestId("scroll"));
  height = 1800; flushLayout();
  expect(top).toBe(400);
  expect(following.current).toBe(false);
});

it("respects even a small deliberate upward scroll near the live end", () => {
  render(<Harness />); flushLayout();
  fireEvent.wheel(screen.getByTestId("scroll"), { deltaY: -20 });
  top = 780; fireEvent.scroll(screen.getByTestId("scroll"));
  height = 1800; flushLayout();
  expect(top).toBe(780);
  expect(following.current).toBe(false);
  top = 1600; fireEvent.scroll(screen.getByTestId("scroll"));
  expect(following.current).toBe(true);
});

it("does not yank the viewport when the reader opens working notes", () => {
  render(<Harness streaming={false} />); flushLayout();
  fireEvent.pointerDown(screen.getByRole("button", { name: "Open working notes" }));
  height = 1800; flushLayout();
  expect(top).toBe(800);
  expect(following.current).toBe(false);
});

it("lets the reader drag the scrollbar up while the reply is still growing (#2072)", () => {
  render(<Harness />); flushLayout();
  expect(top).toBe(800);
  // A scrollbar drag fires no wheel/key event, and while streaming the reply
  // grows between the drag and its scroll event.
  top = 300; height = 1100;
  fireEvent.scroll(screen.getByTestId("scroll")); flushLayout();
  expect(following.current).toBe(false);
  height = 1400; flushLayout();
  expect(top).toBe(300);
  // Dragging back to the live end follows again, even as it grows.
  top = 1180; height = 1420;
  fireEvent.scroll(screen.getByTestId("scroll")); flushLayout();
  expect(following.current).toBe(true);
  height = 1600; flushLayout();
  expect(top).toBe(1400);
});

it("exposes reactive isScrolledAway when user scrolls up and clears on jump back", () => {
  render(<Harness streaming />); flushLayout();
  const scroll = screen.getByTestId("scroll");
  expect(scroll).toHaveAttribute("data-away", "false");
  top = 300; height = 1100;
  fireEvent.scroll(scroll); flushLayout();
  expect(scroll).toHaveAttribute("data-away", "true");
  fireEvent.click(screen.getByRole("button", { name: "Follow" })); flushLayout();
  expect(scroll).toHaveAttribute("data-away", "false");
});
