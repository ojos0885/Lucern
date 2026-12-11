"use client";

/**
 * ``prefers-reduced-motion`` as React state, shared by the reader's parse
 * comparison and the import-quality review panel.
 *
 * It is a hook rather than a media query in CSS because the reduced-motion
 * branch is not a style change: the drag surface is replaced by three buttons,
 * which is behaviour. Listening for ``change`` keeps a mid-session OS switch
 * working in both directions.
 */

import { useEffect, useState } from "react";

export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const query = window.matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => setReduced(query.matches);
    sync();
    query.addEventListener("change", sync);
    return () => query.removeEventListener("change", sync);
  }, []);
  return reduced;
}

export default useReducedMotion;
