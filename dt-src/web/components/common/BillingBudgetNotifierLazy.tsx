"use client";

import { lazy, Suspense } from "react";

const BillingBudgetNotifier = lazy(() => import("./BillingBudgetNotifier"));

export default function BillingBudgetNotifierLazy() {
  return (
    <Suspense fallback={null}>
      <BillingBudgetNotifier />
    </Suspense>
  );
}
