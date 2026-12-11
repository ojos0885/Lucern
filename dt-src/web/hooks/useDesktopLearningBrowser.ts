import { useSyncExternalStore } from "react";
import { isDesktopRuntime } from "@/lib/runtime-surface-policy";

// Electron installs its preload bridge before hydration and keeps it for the life of the page.
const subscribe = () => () => {};
const hasDesktopBrowser = () => isDesktopRuntime() || Boolean(window.learningBrowser);
const serverSnapshot = () => false;

export function useDesktopLearningBrowser() {
  return useSyncExternalStore(subscribe, hasDesktopBrowser, serverSnapshot);
}
