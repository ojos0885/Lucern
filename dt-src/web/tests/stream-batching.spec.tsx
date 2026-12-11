import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useSmoothStreamText } from "@/hooks/useSmoothStreamText";

afterEach(() => vi.useRealTimers());
describe("streamed answers", () => {
  it("shows a burst without a typewriter backlog and coalesces rapid deltas", () => {
    vi.useFakeTimers();
    const { result, rerender } = renderHook(({ text }) => useSmoothStreamText(text, true), { initialProps: { text: "" } });
    rerender({ text: "概率" });
    act(() => vi.advanceTimersByTime(1));
    expect(result.current).toBe("概率");
    for (let i = 0; i < 3; i++) {
      rerender({ text: "概率" + "条件".repeat(i + 1) });
      act(() => vi.advanceTimersByTime(10));
    }
    expect(result.current).toBe("概率");
    const burst = "概率" + "条件".repeat(3000);
    rerender({ text: burst });
    act(() => vi.advanceTimersByTime(11));
    expect(result.current).toBe(burst);
  });
  it("final text and cancellation never wait for pending display work", () => {
    vi.useFakeTimers();
    const { result, rerender } = renderHook(({ text, streaming }) => useSmoothStreamText(text, streaming), { initialProps: { text: "已收到", streaming: true } });
    act(() => vi.advanceTimersByTime(1));
    rerender({ text: "已收到全部公式", streaming: false });
    expect(result.current).toBe("已收到全部公式");
    rerender({ text: "新分支", streaming: true });
    expect(result.current).toBe("新分支");
    act(() => vi.advanceTimersByTime(200));
    expect(result.current).toBe("新分支");
  });
  it("applies same-length corrections, shrinking text and disabled mode immediately", () => {
    const { result, rerender } = renderHook(({ text, enabled }) => useSmoothStreamText(text, true, { enabled }), { initialProps: { text: "概率为零", enabled: true } });
    rerender({ text: "概率为一", enabled: true });
    expect(result.current).toBe("概率为一");
    rerender({ text: "概率", enabled: true });
    expect(result.current).toBe("概率");
    rerender({ text: "概率完整显示", enabled: false });
    expect(result.current).toBe("概率完整显示");
  });
  it("clears pending work after unmount", () => {
    vi.useFakeTimers();
    const { rerender, unmount } = renderHook(({ text }) => useSmoothStreamText(text, true), { initialProps: { text: "" } });
    rerender({ text: "等待" });
    unmount();
    expect(vi.getTimerCount()).toBe(0);
  });
});
