"use client";

import { lazy, Suspense } from "react";

const LazyToastViewport = lazy(() => import("./ToastViewport"));

export default function ToastViewportLazy() {
  return (
    <Suspense fallback={null}>
      <LazyToastViewport />
    </Suspense>
  );
}
