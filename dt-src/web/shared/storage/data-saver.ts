"use client";

import { useSyncExternalStore } from "react";
import { browserStorage } from "./store";

export const DATA_SAVER_STORAGE_KEY = "dt.dataSaverMode";
const DATA_SAVER_EVENT = "dt:data-saver-mode";

export function readDataSaverMode(): boolean {
  if (typeof window === "undefined") return false;
  return browserStorage.readRaw("local", DATA_SAVER_STORAGE_KEY) === "1";
}

export function writeDataSaverMode(enabled: boolean): void {
  if (typeof window === "undefined") return;
  try {
    if (enabled) {
      browserStorage.writeRaw("local", DATA_SAVER_STORAGE_KEY, "1");
    } else {
      browserStorage.removeRaw("local", DATA_SAVER_STORAGE_KEY);
    }
    window.dispatchEvent(new CustomEvent(DATA_SAVER_EVENT, { detail: enabled }));
  } catch {
    // Ignore restricted storage environments.
  }
}

function subscribeDataSaverMode(callback: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  window.addEventListener(DATA_SAVER_EVENT, callback);
  window.addEventListener("storage", callback);
  return () => {
    window.removeEventListener(DATA_SAVER_EVENT, callback);
    window.removeEventListener("storage", callback);
  };
}

export function useDataSaverMode(): boolean {
  return useSyncExternalStore(
    subscribeDataSaverMode,
    readDataSaverMode,
    () => false,
  );
}
