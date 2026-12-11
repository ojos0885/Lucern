"use client";

import { useSyncExternalStore } from "react";
import {
  getReadingLocator,
  getReadingTimeSeconds,
  subscribeReadingViewport,
} from "@/lib/reading-turn-state";

const serverLocator = () => 0;
const serverTime = () => null;

export function useReadingLocator(): number {
  return useSyncExternalStore(subscribeReadingViewport, getReadingLocator, serverLocator);
}

export function useReadingTimeSeconds(): number | null {
  return useSyncExternalStore(subscribeReadingViewport, getReadingTimeSeconds, serverTime);
}
