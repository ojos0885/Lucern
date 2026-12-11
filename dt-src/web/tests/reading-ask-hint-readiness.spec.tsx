import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useReadingAskHint } from "@/hooks/useReadingAskHint";
import { fetchReadingAskHint } from "@/lib/reading-workspace-api";

vi.mock("@/lib/reading-workspace-api", () => ({ fetchReadingAskHint: vi.fn() }));
const fetchHint = vi.mocked(fetchReadingAskHint);
const ready = {
  allowModel: true,
  workspaceId: "reading-fixture",
  materialId: "probability-pdf",
  materialReady: true,
  routeSessionId: "session-1" as string | null,
  sessionId: "session-1" as string | null,
  isStreaming: false,
  messageCount: 2,
  locator: 1,
  selection: "",
};
const advance = async (ms = 250) => {
  await act(async () => { await vi.advanceTimersByTimeAsync(ms); });
};

beforeEach(() => {
  vi.useFakeTimers();
  fetchHint.mockReset().mockResolvedValue("为什么先对 y 积分？");
});
afterEach(() => vi.useRealTimers());

describe("reading suggestions only start against ready context", () => {
  it("never bills a passive open, resume, page turn or selection without explicit opt-in", async () => {
    const passive = { ...ready, allowModel: undefined };
    const view = renderHook(useReadingAskHint, { initialProps: passive });
    await advance(5000);
    view.rerender({ ...passive, locator: 58 });
    await advance(5000);
    view.rerender({ ...passive, locator: 58, selection: "标准化公式", messageCount: 4 });
    await advance(5000);
    expect(fetchHint).not.toHaveBeenCalled();
    expect(view.result.current).toBe("");
  });
  it("waits for the routed session instead of billing a sessionless hydration request", async () => {
    const view = renderHook(useReadingAskHint, { initialProps: { ...ready, sessionId: null as string | null } });
    await advance(1000);
    expect(fetchHint).not.toHaveBeenCalled();
    view.rerender(ready);
    await advance();
    expect(fetchHint).toHaveBeenCalledTimes(1);
    expect(fetchHint).toHaveBeenCalledWith("reading-fixture", { sessionId: "session-1", locator: 1, selection: "" }, { signal: expect.any(AbortSignal) });
    expect(view.result.current).toBe("为什么先对 y 积分？");
  });

  it("does not use an old conversation while opening a new local draft", async () => {
    const view = renderHook(useReadingAskHint, { initialProps: { ...ready, routeSessionId: null } });
    await advance();
    expect(fetchHint).not.toHaveBeenCalled();
    view.rerender({ ...ready, routeSessionId: null, sessionId: null, messageCount: 0 });
    await advance();
    expect(fetchHint).toHaveBeenCalledTimes(1);
    expect(fetchHint.mock.calls[0][1]?.sessionId).toBe("");
  });

  it("waits through user and assistant message additions until the turn completes", async () => {
    const view = renderHook(useReadingAskHint, { initialProps: { ...ready, isStreaming: true } });
    await advance();
    view.rerender({ ...ready, isStreaming: true, messageCount: 3 });
    await advance();
    view.rerender({ ...ready, isStreaming: true, messageCount: 4 });
    await advance();
    expect(fetchHint).not.toHaveBeenCalled();
    view.rerender({ ...ready, messageCount: 4 });
    await advance();
    expect(fetchHint).toHaveBeenCalledTimes(1);
  });

  it("coalesces rapid page and selection changes into the final context", async () => {
    const view = renderHook(useReadingAskHint, { initialProps: ready });
    await advance(100);
    view.rerender({ ...ready, locator: 2 });
    await advance(100);
    view.rerender({ ...ready, locator: 3, selection: "区域边界" });
    await advance();
    expect(fetchHint).toHaveBeenCalledTimes(1);
    expect(fetchHint.mock.calls[0][1]).toEqual({ sessionId: "session-1", locator: 3, selection: "区域边界" });
  });

  it("hides an old result and ignores a late response after switching sessions", async () => {
    let resolveOld!: (hint: string) => void;
    fetchHint.mockImplementationOnce(() => new Promise(resolve => { resolveOld = resolve; }));
    const view = renderHook(useReadingAskHint, { initialProps: ready });
    await advance();
    const signal = fetchHint.mock.calls[0][2]?.signal;
    view.rerender({ ...ready, routeSessionId: "session-2", sessionId: "session-2" });
    expect(signal?.aborted).toBe(true);
    await act(async () => { resolveOld("过期问题"); });
    expect(view.result.current).toBe("");
    await advance();
    expect(fetchHint).toHaveBeenCalledTimes(2);
    expect(view.result.current).toBe("为什么先对 y 积分？");
  });

  it("cancels a pending timer before a live turn starts", async () => {
    const view = renderHook(useReadingAskHint, { initialProps: ready });
    await advance(100);
    view.rerender({ ...ready, isStreaming: true });
    await advance(1000);
    expect(fetchHint).not.toHaveBeenCalled();
    expect(view.result.current).toBe("");
  });

  it("uses the static placeholder on failure without retrying", async () => {
    fetchHint.mockRejectedValueOnce(new Error("unavailable"));
    const view = renderHook(useReadingAskHint, { initialProps: ready });
    await advance(2000);
    expect(view.result.current).toBe("");
    expect(fetchHint).toHaveBeenCalledTimes(1);
    view.rerender({ ...ready });
    await advance(2000);
    expect(fetchHint).toHaveBeenCalledTimes(1);
  });

  it("never calls a model for a missing or processing material", async () => {
    const view = renderHook(useReadingAskHint, { initialProps: { ...ready, materialId: "", materialReady: false } });
    await advance();
    view.rerender({ ...ready, materialReady: false });
    await advance();
    expect(fetchHint).not.toHaveBeenCalled();
    view.rerender(ready);
    await advance();
    expect(fetchHint).toHaveBeenCalledTimes(1);
  });

  it("cancels before unmount and hides a previous material's suggestion", async () => {
    const view = renderHook(useReadingAskHint, { initialProps: ready });
    await advance();
    expect(view.result.current).not.toBe("");
    view.rerender({ ...ready, materialId: "another-pdf" });
    expect(view.result.current).toBe("");
    view.unmount();
    await advance();
    expect(fetchHint).toHaveBeenCalledTimes(1);
  });
});
