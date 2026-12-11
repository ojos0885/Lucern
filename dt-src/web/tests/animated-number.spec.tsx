import { act, renderHook } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useAnimatedNumber } from "@/lib/use-animated-number";

let reduced = false;
let now = 0;
let nextFrame = 1;
const listeners = new Set<() => void>();
const frames = new Map<number, FrameRequestCallback>();

beforeEach(() => {
  reduced = false;
  now = 0;
  nextFrame = 1;
  listeners.clear();
  frames.clear();
  vi.spyOn(window, "matchMedia").mockImplementation(query => ({
    media: query,
    get matches() { return reduced; },
    addEventListener: (_type: string, listener: () => void) => listeners.add(listener),
    removeEventListener: (_type: string, listener: () => void) => listeners.delete(listener),
  }) as unknown as MediaQueryList);
  vi.spyOn(performance, "now").mockImplementation(() => now);
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => {
    const id = nextFrame++;
    frames.set(id, callback);
    return id;
  });
  vi.stubGlobal("cancelAnimationFrame", (id: number) => frames.delete(id));
});
afterEach(() => vi.unstubAllGlobals());

function advanceFrame(time: number) {
  act(() => {
    now = time;
    const pending = [...frames.values()];
    frames.clear();
    pending.forEach(callback => callback(time));
  });
}

function preferReduced(value: boolean) {
  act(() => {
    reduced = value;
    listeners.forEach(listener => listener());
  });
}

it("retargets an active animation from its current frame and cancels on unmount", () => {
  const { result, rerender, unmount } = renderHook(({ value }) => useAnimatedNumber(value), { initialProps: { value: 0 } });
  rerender({ value: 100 });
  expect(result.current).toBe(0);
  advanceFrame(300);
  expect(result.current).toBe(88);
  rerender({ value: 200 });
  expect(result.current).toBe(88);
  expect(frames.size).toBe(1);
  advanceFrame(600);
  expect(result.current).toBe(186);
  advanceFrame(900);
  expect(result.current).toBe(200);
  rerender({ value: 300 });
  unmount();
  expect(frames.size).toBe(0);
  expect(listeners.size).toBe(0);
});

it("uses final values for live reduced-motion changes without reviving a stale frame", () => {
  reduced = true;
  const { result, rerender } = renderHook(({ value }) => useAnimatedNumber(value), { initialProps: { value: 10 } });
  rerender({ value: 50 });
  expect(result.current).toBe(50);
  expect(frames.size).toBe(0);
  preferReduced(false);
  expect(result.current).toBe(50);
  rerender({ value: 100 });
  advanceFrame(300);
  expect(result.current).toBe(94);
  preferReduced(true);
  expect(result.current).toBe(100);
  expect(frames.size).toBe(0);
  preferReduced(false);
  expect(result.current).toBe(100);
  expect(frames.size).toBe(0);
});

it("treats a nonpositive duration as an immediate value", () => {
  const { result, rerender } = renderHook(({ value }) => useAnimatedNumber(value, 0), { initialProps: { value: 1 } });
  rerender({ value: 9 });
  expect(result.current).toBe(9);
  expect(frames.size).toBe(0);
});

it("renders a stable server snapshot without reading browser media state", () => {
  function NumberLabel() { return <span>{useAnimatedNumber(42)}</span>; }
  reduced = true;
  expect(renderToString(<NumberLabel />)).toBe("<span>42</span>");
  expect(window.matchMedia).not.toHaveBeenCalled();
  expect(frames.size).toBe(0);
});
