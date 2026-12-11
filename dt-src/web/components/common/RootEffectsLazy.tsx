"use client";

import { lazy, Suspense } from "react";

const LazyRootEffects = lazy(() => import("./RootEffects"));

export default function RootEffectsLazy() {
  return (
    <Suspense fallback={null}>
      <LazyRootEffects />
    </Suspense>
  );
}
