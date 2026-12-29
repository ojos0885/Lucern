import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { observeReadingSize } from "@/components/reading/observeReadingSize";
import { useReadingLineAnchor } from "@/components/reading/useReadingLineAnchor";

let resize: () => void;
const disconnect = vi.fn();
const observe = vi.fn();

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("ResizeObserver", class {
    constructor(callback: () => void) { resize = callback; }
    observe = observe;
    disconnect = disconnect;
  });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

it("shares one frame across targets and window changes and cancels it on disposal", () => {
  const measure = vi.fn();
  const stop = observeReadingSize(
    [document.body, null, document.documentElement], measure, { watchWindow: true },
  );
  expect(observe).toHaveBeenCalledTimes(2);
  resize();
  window.dispatchEvent(new Event("resize"));
  resize();
  expect(measure).not.toHaveBeenCalled();
  vi.advanceTimersToNextFrame();
  expect(measure).toHaveBeenCalledOnce();
  resize();
  stop();
  window.dispatchEvent(new Event("resize"));
  vi.advanceTimersToNextFrame();
  expect(measure).toHaveBeenCalledOnce();
  expect(disconnect).toHaveBeenCalledOnce();
});

it("uses window resize when observers are unavailable", () => {
  vi.stubGlobal("ResizeObserver", undefined);
  const measure = vi.fn();
  const stop = observeReadingSize([document.body], measure);
  window.dispatchEvent(new Event("resize"));
  vi.advanceTimersToNextFrame();
  expect(measure).toHaveBeenCalledOnce();
  stop();
  window.dispatchEvent(new Event("resize"));
  vi.advanceTimersToNextFrame();
  expect(measure).toHaveBeenCalledOnce();
});

it("restores a line after layout, but never overrides a newer scroll or a removed article", () => {
  const viewport = document.createElement("div");
  const article = document.createElement("article");
  const glyph = document.createElement("span");
  viewport.append(article);
  article.append(glyph);
  viewport.scrollTop = 100;
  let top = 148;
  glyph.getBoundingClientRect = () => new DOMRect(0, top - viewport.scrollTop, 20, 18);
  const previous = Object.getOwnPropertyDescriptor(document, "elementFromPoint");
  Object.defineProperty(document, "elementFromPoint", { configurable: true, value: () => glyph });
  const host = { current: viewport };
  const body = { current: article };
  const { result, unmount } = renderHook(() => useReadingLineAnchor(host, body, "lesson", true));
  try {
    top += 53;
    resize();
    expect(viewport.scrollTop).toBe(100);
    vi.advanceTimersToNextFrame();
    expect(viewport.scrollTop).toBe(153);
    top += 36;
    resize();
    viewport.scrollTop = 217;
    viewport.dispatchEvent(new Event("scroll"));
    vi.advanceTimersToNextFrame();
    expect(viewport.scrollTop).toBe(217);
    act(() => result.current.current());
    top += 10;
    resize();
    vi.advanceTimersToNextFrame();
    expect(viewport.scrollTop).toBe(227);
    glyph.remove();
    top += 20;
    resize();
    vi.advanceTimersToNextFrame();
    expect(viewport.scrollTop).toBe(227);
  } finally {
    unmount();
    if (previous) Object.defineProperty(document, "elementFromPoint", previous);
    else Reflect.deleteProperty(document, "elementFromPoint");
  }
  expect(disconnect).toHaveBeenCalledOnce();
});
