"use client";

import { useEffect, useState, useSyncExternalStore } from "react";

const REDUCED_MOTION_QUERY = "(prefers-reduced-motion: reduce)";

function readReducedMotion(): boolean {
  return typeof window !== "undefined" && Boolean(window.matchMedia?.(REDUCED_MOTION_QUERY).matches);
}

function subscribeReducedMotion(onChange: () => void): () => void {
  const query = window.matchMedia?.(REDUCED_MOTION_QUERY);
  if (!query) return () => {};
  query.addEventListener("change", onChange);
  return () => query.removeEventListener("change", onChange);
}

const serverReducedMotion = () => false;

/**
 * Count a number up or down over `duration`, easing out.
 *
 * The animated value is decoration: assistive tech must hear the final number
 * once, not every frame. Callers render this behind `aria-hidden` and the real
 * value in a visually-hidden span. Reduced motion returns the value directly.
 */
export function useAnimatedNumber(value: number, duration = 600): number {
  const reduced = useSyncExternalStore(subscribeReducedMotion, readReducedMotion, serverReducedMotion);
  const immediate = reduced || duration <= 0;
  const [animation, setAnimation] = useState({
    generation: 0,
    target: value,
    from: value,
    display: value,
    duration,
    immediate,
  });

  // A changed target starts at the last displayed frame. Changing motion
  // preference starts at the final value instead of reviving a stale frame.
  if (animation.target !== value || animation.duration !== duration || animation.immediate !== immediate) {
    const from = immediate || animation.immediate ? value : animation.display;
    setAnimation({ generation: animation.generation + 1, target: value, from, display: from, duration, immediate });
  }

  const { generation, target, from, duration: animationDuration, immediate: animationImmediate } = animation;
  useEffect(() => {
    if (animationImmediate || from === target) return;
    const start = performance.now();
    let frame = 0;
    let cancelled = false;
    const tick = (now: number) => {
      if (cancelled) return;
      const progress = Math.min(1, Math.max(0, (now - start) / animationDuration));
      const eased = 1 - Math.pow(1 - progress, 3);
      // A frame queued for an older target cannot overwrite a newer cycle.
      setAnimation(current => current.generation === generation
        ? { ...current, display: Math.round(from + (target - from) * eased) }
        : current);
      if (progress < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => {
      cancelled = true;
      cancelAnimationFrame(frame);
    };
  }, [animationDuration, animationImmediate, from, generation, target]);

  return immediate ? value : animation.display;
}
