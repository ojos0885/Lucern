"use client";

import { lazy, Suspense, useEffect } from "react";
import {
  FEYNMAN_RUBRIC_OPEN_EVENT,
  isFeynmanHostListenerActive,
  queuePendingFeynmanRubric,
  type OpenFeynmanRubricDetail,
} from "./events";

const LazyFeynmanHost = lazy(() => import("./FeynmanHost"));

export default function FeynmanHostLazy() {
  // Buffer any custom event fired before the lazy FeynmanHost chunk finishes mounting
  useEffect(() => {
    const bufferEarlyOpen = (event: Event) => {
      if (isFeynmanHostListenerActive()) return;
      const detail = (event as CustomEvent<OpenFeynmanRubricDetail>).detail;
      if (detail) {
        queuePendingFeynmanRubric(detail);
      }
    };
    window.addEventListener(FEYNMAN_RUBRIC_OPEN_EVENT, bufferEarlyOpen);
    return () => {
      window.removeEventListener(FEYNMAN_RUBRIC_OPEN_EVENT, bufferEarlyOpen);
    };
  }, []);

  return (
    <Suspense fallback={null}>
      <LazyFeynmanHost />
    </Suspense>
  );
}
