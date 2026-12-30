import { useMemo, useSyncExternalStore } from "react";

interface PlaybackSample { time: number; duration: number }

export function createPlaybackClock(duration: number) {
  let displayed: PlaybackSample = { time: 0, duration };
  let latest = displayed;
  let lastPublished = -Infinity;
  let timer: ReturnType<typeof setTimeout> | null = null;
  const listeners = new Set<() => void>();
  const publish = () => {
    if (timer !== null) clearTimeout(timer);
    timer = null;
    if (latest.time === displayed.time && latest.duration === displayed.duration) return;
    displayed = latest;
    lastPublished = performance.now();
    listeners.forEach(notify => notify());
  };
  return {
    subscribe(notify: () => void) {
      listeners.add(notify);
      return () => {
        listeners.delete(notify);
        if (listeners.size === 0 && timer !== null) { clearTimeout(timer); timer = null; }
      };
    },
    snapshot: () => displayed,
    setTime(time: number) { latest = { ...latest, time }; publish(); },
    sample(time: number, duration: number) {
      latest = { time, duration: Number.isFinite(duration) ? duration : latest.duration };
      const remaining = 250 - (performance.now() - lastPublished);
      if (remaining <= 0) publish();
      else if (timer === null && listeners.size) timer = setTimeout(publish, remaining);
    },
  };
}

// ReadingWorkspaceStage keys the player by material, so each material owns a fresh clock.
export function useMediaPlaybackClock(initialDuration: number) {
  const clock = useMemo(() => createPlaybackClock(initialDuration), [initialDuration]);
  const displayed = useSyncExternalStore(clock.subscribe, clock.snapshot, clock.snapshot);
  return { ...displayed, setTime: clock.setTime, sample: clock.sample };
}
