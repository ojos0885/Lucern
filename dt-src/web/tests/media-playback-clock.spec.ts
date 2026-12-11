import { expect, it, vi } from "vitest";
import { createPlaybackClock } from "@/components/reading/workspace/media/useMediaPlaybackClock";

it("caps tick notifications at four per second and flushes deliberate seeks immediately", () => {
  vi.useFakeTimers({ toFake: ["performance", "setTimeout", "clearTimeout"] });
  try {
    const clock = createPlaybackClock(80);
    const notify = vi.fn();
    const unsubscribe = clock.subscribe(notify);
    for (let i = 0; i < 25; i++) {
      clock.sample((i+1)/25, 80);
      vi.advanceTimersByTime(39);
    }
    expect(notify).toHaveBeenCalledTimes(4);
    clock.setTime(60);
    expect(clock.snapshot()).toEqual({time: 60, duration: 80});
    vi.advanceTimersByTime(300);
    expect(notify).toHaveBeenCalledTimes(5);
    unsubscribe();
  } finally { vi.useRealTimers(); }
});
