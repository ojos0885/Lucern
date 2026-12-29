import { afterEach, expect, it, vi } from "vitest";
import { runReadingExtension } from "@/lib/reading-api";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

it.each(["stop", "timeout"])("retains both the speech deadline and %s while fetching stored text", async (reason) => {
  vi.useFakeTimers();
  // Native timeout clocks are independent of fake timers.
  const clock = vi.spyOn(AbortSignal, "timeout").mockImplementation((delay) => {
    const controller = new AbortController();
    setTimeout(() => controller.abort(new DOMException("expired", "TimeoutError")), delay);
    return controller.signal;
  });
  const request = vi.fn((_url: string, init: RequestInit) => new Promise<Response>((_, reject) => {
    const signal = init.signal!;
    signal.addEventListener("abort", () => reject(signal.reason), { once: true });
  }));
  vi.stubGlobal("fetch", request);
  const stop = new AbortController();
  const call = runReadingExtension("lesson", "read_aloud", "read", { locator: 3 }, stop.signal);
  const result = expect(call).rejects.toMatchObject({ name: reason === "stop" ? "AbortError" : "TimeoutError" });
  expect(request).toHaveBeenCalledOnce();
  const init = request.mock.calls[0][1];
  expect(JSON.parse(String(init.body))).toEqual({ locator: 3 });
  expect(clock).toHaveBeenCalledWith(8_000);
  vi.advanceTimersByTime(7_999);
  expect(init.signal?.aborted).toBe(false);
  if (reason === "stop") stop.abort();
  else vi.advanceTimersByTime(1);
  await result;
  expect(stop.signal.aborted).toBe(reason === "stop");
});
