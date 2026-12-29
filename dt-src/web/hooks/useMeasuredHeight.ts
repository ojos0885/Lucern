"use client";

import { useEffect, useRef, useState } from "react";

export function useMeasuredHeight<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [height, setHeight] = useState(0);

  useEffect(() => {
    const element = ref.current;
    if (!element || typeof ResizeObserver === "undefined") return;

    let frame: number | null = null;
    let previous: number | undefined;
    const measure = () => {
      frame = null;
      const next = element.getBoundingClientRect().height;
      if (next === previous) return;
      previous = next;
      setHeight(next);
    };
    // The reader can replace the composer with its guide during the first
    // resize delivery. Read the settled box, including a transition to zero.
    const schedule = () => {
      if (frame === null) frame = window.requestAnimationFrame(measure);
    };
    const observer = new ResizeObserver(schedule);
    observer.observe(element);
    schedule();
    return () => {
      observer.disconnect();
      if (frame !== null) window.cancelAnimationFrame(frame);
    };
  }, []);

  return { ref, height };
}
