"use client";

import { useSyncExternalStore } from "react";
import { configuredModelSnapshot, subscribeToConfiguredModel } from "@/lib/llm-options";

export const SAMPLE_DEMO_ASK_EVENT = "lucern:sample-demo-ask";

export type DemoActionKind = "explain" | "translate" | "guide" | "quiz" | "ask";

export interface SampleDemoAskDetail {
  quote?: string;
  prompt?: string;
  locator?: number;
  action?: DemoActionKind;
  /** Only `"user"` (manually typed follow-ups) should render a right-aligned user bubble. */
  source?: "user" | "auto";
  ts?: number;
}

let lastDemoAskDetail: SampleDemoAskDetail | null = null;

export function publishSampleDemoAsk(detail: SampleDemoAskDetail): void {
  const stamped: SampleDemoAskDetail = { ...detail, ts: Date.now() };
  lastDemoAskDetail = stamped;
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent<SampleDemoAskDetail>(SAMPLE_DEMO_ASK_EVENT, { detail: stamped }));
  }
}

export function consumeRecentSampleDemoAsk(maxAgeMs = 8000): SampleDemoAskDetail | null {
  if (!lastDemoAskDetail) return null;
  const age = Date.now() - (lastDemoAskDetail.ts ?? 0);
  const out = age <= maxAgeMs ? lastDemoAskDetail : null;
  lastDemoAskDetail = null;
  return out;
}

export function useHasConfiguredModel(): boolean | null {
  return useSyncExternalStore(subscribeToConfiguredModel, configuredModelSnapshot, () => null);
}
