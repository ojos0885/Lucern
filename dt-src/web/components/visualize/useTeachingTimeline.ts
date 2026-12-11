"use client";

import { useCallback, useEffect, useRef } from "react";

type Track = {
  target: Element;
  keyframes: Keyframe[];
  timing: KeyframeAnimationOptions;
};

/** Each demonstration owns its native animations until it finishes or is interrupted. */
export function useTeachingTimeline() {
  const active = useRef<(() => void) | undefined>(undefined);
  const stop = useCallback(() => active.current?.(), []);
  useEffect(() => stop, [stop]);

  const play = useCallback((
    tracks: Track[],
    finish: () => void,
    onProgress?: (progress: number) => void,
  ) => {
    stop();
    const preference = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    if (preference?.matches || !tracks.length) {
      finish();
      return;
    }

    const animations: Animation[] = [];
    let frame: number | undefined;
    const cancel = () => {
      if (active.current !== cancel) return;
      active.current = undefined;
      preference?.removeEventListener?.("change", changed);
      if (frame !== undefined) cancelAnimationFrame(frame);
      for (const animation of animations) animation.cancel();
    };
    const complete = () => {
      if (active.current !== cancel) return;
      cancel();
      finish();
    };
    const changed = () => {
      if (preference?.matches) complete();
    };

    active.current = cancel;
    preference?.addEventListener?.("change", changed);
    try {
      for (const { target, keyframes, timing } of tracks) {
        animations.push(target.animate(keyframes, timing));
      }
      void Promise.all(animations.map(animation => animation.finished)).then(complete, complete);
      if (onProgress) {
        // The numeric plot follows the first native effect's clock, including seeks.
        const sample = () => {
          if (active.current !== cancel) return;
          onProgress(animations[0].effect?.getComputedTiming().progress ?? 0);
          frame = requestAnimationFrame(sample);
        };
        sample();
      }
    } catch {
      complete();
    }
  }, [stop]);

  return { play, stop };
}
